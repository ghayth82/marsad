"""حماية نموذج البلاغات العام من الإغراق والإساءة (r2 B3، B4، B5، I1).

- الطلبات من مواقع أخرى تُرفض: Sec-Fetch-Site: cross-site، أو Origin لا يطابق عنوان البرنامج.
- رمز نموذج موقّع بوقت إصداره (HMAC، دون ملفات تعريف): يُصدر مع الصفحة، ولا يُقبل قبل 3 ثوانٍ ولا بعد ساعتين،
  ولا يُستعمل مرتين.
- الحجم يُرفض قبل قراءة الجسم (Content-Length، أو العدّ أثناء الاستلام)، وكل محاولة كبيرة تُحسب على حد الجهاز.
- الصورة تُفحص أبعادها قبل فكّها (لا قنابل ضغط)، وتُعالج صورة عامة واحدة في كل مرة.
- عند موجة بلاغات (أكثر من SURGE_PER_MIN في الدقيقة): سؤال حساب بالعربية في النموذج لمدة نصف ساعة،
  وتنبيه واحد مجمّع بدل تنبيه لكل بلاغ، والبلاغات المتشابهة تُجمع في صف واحد.
- التنبيهات الخارجية (تيليغرام) لا تحمل نص البلاغ، والروابط فيها معطّلة (hxxps://، [.]).
"""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets
import threading
import time
from collections import deque
from urllib.parse import urlparse

from marsad import crypto

PUBLIC_MAX_BODY = 9 * 1024 * 1024  # أكبر من حد الصورة (8 ميغابايت) بقليل للنص والحقول
PUBLIC_MAX_PIXELS = 25_000_000
PUBLIC_MAX_SIDE = 8000
MIN_SECONDS = 3
MAX_AGE = 2 * 3600
SURGE_PER_MIN = 20
SURGE_FOR = 30 * 60
GROUP_WINDOW_MIN = 10
GROUP_SIMILARITY = 0.6

_used: dict[str, float] = {}
_used_lock = threading.Lock()
_recent: deque[float] = deque(maxlen=5000)
_surge_until = 0.0
_surge_notified = 0.0
UPLOAD_SLOT = threading.BoundedSemaphore(1)  # صورة عامة واحدة تُفك في كل مرة


class Blocked(Exception):
    """رفض بلا تفاصيل تفيد المهاجم؛ الرسالة للزائر الحقيقي."""


def _key() -> bytes:
    return hashlib.sha256(("marsad-tipform:" + crypto.master_secret()).encode()).digest()


# ---------- الموجة ----------

def note_tip(now: float | None = None) -> bool:
    """يسجّل بلاغًا وصل. يُرجع True إن بدأت موجة الآن (لتنبيه واحد مجمّع)."""
    global _surge_until
    now = now or time.time()
    _recent.append(now)
    n = sum(1 for t in _recent if now - t < 60)
    started = False
    if n > SURGE_PER_MIN:
        started = _surge_until < now
        _surge_until = now + SURGE_FOR
    return started


def surge(now: float | None = None) -> bool:
    return _surge_until > (now or time.time())


def reset() -> None:
    """للاختبارات."""
    global _surge_until, _surge_notified
    _recent.clear()
    _used.clear()
    _surge_until = _surge_notified = 0.0


# ---------- رمز النموذج والسؤال ----------

AR_DIGITS = str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩")
WORDS = {1: "واحد", 2: "اثنان", 3: "ثلاثة", 4: "أربعة", 5: "خمسة", 6: "ستة", 7: "سبعة", 8: "ثمانية", 9: "تسعة"}


def issue(now: float | None = None, challenge: bool | None = None) -> dict:
    """رمز جديد للنموذج، ومعه سؤال حساب حين تكون موجة."""
    ts = int(now or time.time())
    nonce = secrets.token_hex(6)
    ask = surge() if challenge is None else challenge
    q, ans = "", ""
    if ask:
        a, b = secrets.randbelow(8) + 1, secrets.randbelow(8) + 1
        q, ans = f"كم يساوي {WORDS[a]} + {WORDS[b]}؟ (اكتب الرقم)", str(a + b)
    body = f"{ts}.{nonce}.{hashlib.sha256((ans + nonce).encode()).hexdigest()[:16] if ask else '-'}"
    sig = hmac.new(_key(), body.encode(), hashlib.sha256).hexdigest()[:24]
    return {"token": f"{body}.{sig}", "question": q}


def _digits(s: str) -> str:
    s = (s or "").strip().translate(str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789"))
    return re.sub(r"\D", "", s)


def check(token: str, answer: str = "", now: float | None = None) -> None:
    """يرفع Blocked إن كان الرمز مفقودًا أو مزوّرًا أو سريعًا جدًا أو قديمًا أو مستعملًا، أو الجواب خاطئًا أثناء الموجة."""
    now = now or time.time()
    parts = (token or "").split(".")
    if len(parts) != 4:
        raise Blocked("انتهت صلاحية النموذج. افتح الصفحة من جديد ثم أرسل.")
    ts, nonce, ah, sig = parts
    body = f"{ts}.{nonce}.{ah}"
    if not hmac.compare_digest(hmac.new(_key(), body.encode(), hashlib.sha256).hexdigest()[:24], sig):
        raise Blocked("انتهت صلاحية النموذج. افتح الصفحة من جديد ثم أرسل.")
    try:
        age = now - int(ts)
    except ValueError:
        raise Blocked("انتهت صلاحية النموذج. افتح الصفحة من جديد ثم أرسل.") from None
    if age < MIN_SECONDS:
        raise Blocked("أُرسل النموذج بسرعة كبيرة. انتظر ثوانيَ ثم أرسل.")
    if age > MAX_AGE:
        raise Blocked("انتهت صلاحية النموذج (أكثر من ساعتين). افتح الصفحة من جديد ثم أرسل.")
    if ah != "-" and not hmac.compare_digest(hashlib.sha256((_digits(answer) + nonce).encode()).hexdigest()[:16], ah):
        raise Blocked("جواب سؤال الحساب غير صحيح. حاول ثانية.")
    if ah == "-" and surge(now) and age > 60:
        raise Blocked("نتلقى بلاغات كثيرة الآن. افتح الصفحة من جديد وأجب عن السؤال القصير ثم أرسل.")
    with _used_lock:
        if len(_used) > 20000:
            for k in [k for k, t in _used.items() if now - t > MAX_AGE]:
                _used.pop(k, None)
        if nonce in _used:
            raise Blocked("أُرسل هذا النموذج من قبل. افتح الصفحة من جديد لإرسال بلاغ آخر.")
        _used[nonce] = now


def form_fields(now: float | None = None) -> str:
    """حقول تُضاف إلى نموذج البلاغ: الرمز، وسؤال الحساب أثناء الموجة."""
    from html import escape

    t = issue(now)
    out = f'<input type="hidden" name="form_token" value="{escape(t["token"])}">'
    if t["question"]:
        out += (f'<p class="box amber">نتلقى بلاغات كثيرة الآن، فنطلب جوابًا قصيرًا لنتأكد أن المرسل شخص.</p>'
                f'<label for="q">{escape(t["question"])}</label><input id="q" name="answer" inputmode="numeric" maxlength="3" required>')
    return out


# ---------- من أين جاء الطلب ----------

def cross_site(headers, host: str, public_base: str = "") -> bool:
    """طلب أرسلته صفحة موقع آخر (نموذج مخفي في صفحة شهيرة يرسل بلاغًا من متصفح كل زائر)."""
    sfs = (headers.get("sec-fetch-site") or "").lower()
    if sfs == "cross-site":
        return True
    origin = (headers.get("origin") or "").strip()
    if not origin or origin == "null":  # «null»: صفحتنا نفسها ترسل دون مُحيل (Referrer-Policy: no-referrer)
        return False
    o = urlparse(origin).netloc.lower()
    allowed = {(host or "").lower()}
    if public_base:
        allowed.add(urlparse(public_base).netloc.lower())
    return o not in allowed


# ---------- الصورة ----------

def image_ok(raw: bytes, max_pixels: int = PUBLIC_MAX_PIXELS, max_side: int = PUBLIC_MAX_SIDE) -> str:
    """رسالة خطأ للزائر أو "" إن كانت الأبعاد مقبولة. تُقرأ الأبعاد من رأس الملف وحده، دون فكّ الصورة."""
    import io

    from PIL import Image

    try:
        with Image.open(io.BytesIO(raw)) as im:
            w, h = im.size
    except Image.DecompressionBombError:
        return "الصورة كبيرة جدًا بالبكسل؛ صغّرها ثم أعد الإرسال."
    except Exception:  # noqa: BLE001 — صورة تالفة: يرفضها الفحص التالي برسالته
        return ""
    if w * h > max_pixels or max(w, h) > max_side:
        return "الصورة كبيرة جدًا بالبكسل؛ صغّرها أو أرسل لقطة شاشة منها."
    return ""


# ---------- تجميع البلاغات المتشابهة ----------

def group_of(db, tip) -> int | None:
    """أول بلاغ متشابه وصل خلال آخر عشر دقائق (النص نفسه تقريبًا، أو الصورة نفسها)؛ البلاغ الجديد يُضم إليه."""
    from datetime import timedelta

    from sqlalchemy import select

    from marsad.campaigns import jaccard
    from marsad.db import utcnow
    from marsad.models.labs import MediaFile
    from marsad.models.tools import Tip
    from marsad.text import normalize_ar

    since = utcnow() - timedelta(minutes=GROUP_WINDOW_MIN)
    mine = normalize_ar(tip.text or "")
    ph = None
    if tip.media_id:
        m = db.get(MediaFile, tip.media_id)
        ph = m.phash if m is not None and m.phash else None
    for t in db.scalars(select(Tip).where(Tip.received_at >= since, Tip.id != tip.id, Tip.channel == tip.channel)
                        .order_by(Tip.id).limit(500)):
        if ph and t.media_id:
            m = db.get(MediaFile, t.media_id)
            if m is not None and m.phash and _ham(m.phash, ph) <= 6:
                return t.group_id or t.id
        other = normalize_ar(t.text or "")
        if len(mine) >= 15 and (mine == other or jaccard(mine, other) >= GROUP_SIMILARITY):
            return t.group_id or t.id
    return None


def _ham(a: str, b: str) -> int:
    try:
        return bin(int(a, 16) ^ int(b, 16)).count("1")
    except ValueError:
        return 99


# ---------- التنبيهات الخارجية ----------

_URL = re.compile(r"\bhttps?://[^\s]+", re.I)


def defang(text: str) -> str:
    """روابط لا تُفتح بضغطة: hxxps://evil[.]example/... (البوت لا يصير قناة تصيّد)."""
    def one(m):
        u = m.group(0)
        u = re.sub(r"^http", "hxxp", u, flags=re.I)
        scheme, _, rest = u.partition("://")
        host, slash, path = rest.partition("/")
        return f"{scheme}://{host.replace('.', '[.]')}{slash}{path}"

    return _URL.sub(one, text or "")


def external_text(kind: str, text: str) -> str:
    """نص التنبيه كما يخرج إلى تيليغرام: البلاغات دون نصها، وكل الروابط معطّلة."""
    if kind.startswith("tip."):
        first = (text or "").split(":", 1)[0].strip() or "بلاغ جديد"
        return f"{first[:80]} — افتح البرنامج لقراءته"
    return defang(text)


# ---------- حجم الطلبات العامة ----------

class PublicBodyLimit:
    """طلبات POST إلى /public/*: حد 9 ميغابايت يُرفض قبل قراءة الجسم (Content-Length)، أو أثناء الاستلام (العدّ)،
    وكل محاولة أكبر تُحسب على حد الجهاز نفسه (بلاغات الساعة)، فلا يرسل عنوان واحد عشرات الطلبات الضخمة."""

    def __init__(self, app, limit: int = PUBLIC_MAX_BODY):
        self.app, self.limit = app, limit

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope.get("method") != "POST" or not str(scope.get("path", "")).startswith("/public/"):
            return await self.app(scope, receive, send)
        from fastapi.responses import HTMLResponse

        from marsad.deskx.pages import TIP_PER_DAY, TIP_PER_HOUR, rate_ok

        ip = (scope.get("client") or ("", 0))[0] or ""
        headers = dict(scope.get("headers") or [])
        cl = headers.get(b"content-length", b"")
        page = HTMLResponse("<!doctype html><meta charset='utf-8'><p dir='rtl'>الطلب أكبر من المسموح (9 ميغابايت).</p>",
                            status_code=413, headers={"Connection": "close"})
        if cl.isdigit() and int(cl) > self.limit:
            rate_ok(ip, "tip", TIP_PER_HOUR, TIP_PER_DAY)  # المحاولة تُحسب
            return await page(scope, receive, send)
        seen = 0
        over = False

        async def counted():
            nonlocal seen, over
            if over:
                return {"type": "http.disconnect"}
            msg = await receive()
            if msg["type"] == "http.request":
                seen += len(msg.get("body", b""))
                if seen > self.limit:
                    over = True
                    rate_ok(ip, "tip", TIP_PER_HOUR, TIP_PER_DAY)
                    from fastapi import HTTPException

                    raise HTTPException(413, "الطلب أكبر من المسموح (9 ميغابايت).")
            return msg

        return await self.app(scope, counted, send)


# ---------- سجل الوصول (r2 B6) ----------

import logging  # noqa: E402 — أسفل الملف: مرشّح السجل وحده يحتاجه


class PublicLogFilter(logging.Filter):
    """سجل الوصول لا يحفظ عنوان أي زائر، ولا يكتب طلبات الصفحات العامة أصلًا (رقم متابعة البلاغ في الرابط):
    «لا نحفظ عنوان جهازك» في نموذج البلاغات صحيحة على الخادم أيضًا."""

    def filter(self, record: logging.LogRecord) -> bool:
        args = record.args
        if isinstance(args, tuple) and len(args) >= 3:
            path = str(args[2])
            if path.startswith("/public/") or "/public/tip" in path:
                return False
            record.args = ("-", *args[1:])
        return True


_FILTER = PublicLogFilter()


def install_log_filter() -> None:
    lg = logging.getLogger("uvicorn.access")
    if _FILTER not in lg.filters:
        lg.addFilter(_FILTER)
    for h in lg.handlers:
        if _FILTER not in h.filters:
            h.addFilter(_FILTER)


def access_log_state() -> dict:
    lg = logging.getLogger("uvicorn.access")
    on = bool(lg.handlers) and not lg.disabled and lg.isEnabledFor(logging.INFO)
    return {"on": on, "filtered": _FILTER in lg.filters,
            "text": ("سجل الوصول مطفأ" if not on else "سجل الوصول يعمل دون عناوين الزوار ودون طلبات الصفحات العامة")
            if _FILTER in lg.filters or not on else "سجل الوصول يحفظ عناوين الزوار"}


def health(db) -> dict:
    """لـ«صحة النظام»: سجل الوصول، ورأس سجل العمليات المتسلسل، وموجة البلاغات."""
    from marsad import audit
    from marsad.deskx import pages

    st = access_log_state()
    warn = []
    try:
        public_form = bool(pages.settings(db)["tip_form"])
    except Exception:  # noqa: BLE001 — صفحة تشخيص
        public_form = False
    if public_form and st["on"] and not st["filtered"]:
        warn.append({"level": "warn", "text": "نموذج البلاغات العام مفتوح وسجل الوصول يحفظ عناوين الزوار، والنموذج يعد بألا نحفظها.",
                     "fix": "شغّل الخادم بـ --no-access-log (كما في Dockerfile)."})
    if surge():
        warn.append({"level": "warn", "text": "موجة بلاغات الآن: النموذج العام يطلب جوابًا قصيرًا، والبلاغات المتشابهة مجمّعة.",
                     "fix": "راجع «بلاغات الجمهور»؛ «ارفض المجموعة» يرفض البلاغات المتشابهة دفعة واحدة."})
    h = audit.head(db)
    return {"access_log": st, "audit_head": h, "surge": surge(), "warnings": warn}
