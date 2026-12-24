"""ضغطتان على زر واحد = طلب واحد.

الواجهة ترسل مع كل طلب كتابة ترويسة Idempotency-Key، وتكرّرها للطلب المطابق (المسار والجسم) ما دام الأول لم يكتمل
أو اكتمل قبل لحظات. الخادم ينفّذ أول طلب بمفتاح ما، ومن يصل بالمفتاح نفسه (من الجلسة نفسها) ينتظره ثم يأخذ رده نفسه،
فلا ادّعاءان ولا تحقيقان من ضغطة مزدوجة أو شبكة بطيئة.

الردود تُحفظ في الذاكرة دقيقة واحدة فقط، ولا يُحفظ رد كبير (ملف). يعمل في عملية الخادم الواحدة (الجهاز)؛
وعلى الخادم بعدة عمليات يبقى منع التكرار في الخدمات نفسها (نص الادّعاء نفسه من المستخدم نفسه خلال عشر ثوانٍ).
"""

from __future__ import annotations

import asyncio
import hashlib
import time

TTL = 60.0
WAIT = 30.0
MAX_BODY = 2 * 1024 * 1024
SAFE = {"GET", "HEAD", "OPTIONS"}


class Idempotency:
    _store: dict[str, dict] = {}

    def __init__(self, app):
        self.app = app

    @classmethod
    def _gc(cls) -> None:
        now = time.monotonic()
        for k in [k for k, v in cls._store.items() if v.get("done") and now - v["at"] > TTL]:
            cls._store.pop(k, None)

    @staticmethod
    def _key(scope) -> str | None:
        headers = dict(scope.get("headers") or [])
        k = headers.get(b"idempotency-key")
        if not k or len(k) > 200:
            return None
        who = headers.get(b"cookie", b"") + b"|" + headers.get(b"authorization", b"")
        raw = b"|".join([hashlib.sha256(who).digest(), scope.get("method", "").encode(), scope.get("path", "").encode(), k])
        return hashlib.sha256(raw).hexdigest()

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope.get("method") in SAFE or not scope.get("path", "").startswith("/api/"):
            return await self.app(scope, receive, send)
        key = self._key(scope)
        if key is None:
            return await self.app(scope, receive, send)
        self._gc()
        cur = self._store.get(key)
        if cur is not None:
            if not cur.get("done"):
                try:
                    await asyncio.wait_for(asyncio.shield(cur["event"].wait()), WAIT)
                except asyncio.TimeoutError:
                    pass
            if cur.get("done") and cur.get("cached"):
                await send({"type": "http.response.start", "status": cur["status"],
                            "headers": [*cur["headers"], (b"x-marsad-replayed", b"1")]})
                await send({"type": "http.response.body", "body": cur["body"]})
                return None
            return await self.app(scope, receive, send)  # الأول لم يُحفظ رده (ملف كبير): يُنفَّذ كما هو
        entry = {"event": asyncio.Event(), "done": False, "at": time.monotonic(), "cached": False}
        self._store[key] = entry
        state = {"status": 500, "headers": [], "body": bytearray(), "big": False}

        async def capture(msg):
            if msg["type"] == "http.response.start":
                state["status"], state["headers"] = msg["status"], list(msg.get("headers") or [])
            elif msg["type"] == "http.response.body" and not state["big"]:
                state["body"] += msg.get("body", b"")
                if len(state["body"]) > MAX_BODY:
                    state["big"], state["body"] = True, bytearray()
            await send(msg)

        try:
            await self.app(scope, receive, capture)
            # ردود الخطأ العابر (503 مشغول، 5xx) لا تُكرَّر: الضغطة التالية تحاول من جديد
            entry["cached"] = not state["big"] and state["status"] < 500
            entry.update(status=state["status"], headers=state["headers"], body=bytes(state["body"]))
        finally:
            entry["done"], entry["at"] = True, time.monotonic()
            entry["event"].set()
            if not entry["cached"]:
                self._store.pop(key, None)
