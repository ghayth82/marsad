"""صندوق بلاغات الجمهور عبر بوت تيليغرام نفسه.

قارئ واحد لرسائل البوت (getUpdates بمؤشر محفوظ) يخدم أمرين: رموز ربط حسابات الفريق (/start الرمز)،
وكل رسالة أخرى بلاغ له رقم متابعة. المحرّر يحوّل البلاغ إلى ادّعاء أو يرفضه، وحين يُعتمد الحكم
يصل صاحب البلاغ الرد إن اختار المحرّر ذلك. معرّف المحادثة يُحفظ مشفّرًا ويُمحى بعد 90 يومًا.
"""

from __future__ import annotations

import re
import secrets
from datetime import timedelta

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from marsad import crypto
from marsad.audit import record
from marsad.db import utcnow
from marsad.models import User
from marsad.models.claims import Claim
from marsad.models.engines import Notification
from marsad.models.tools import Tip
from marsad.rbac.service import get_setting, set_setting
from marsad.reports import alerts

OFFSET = "alerts.telegram_offset"
RETENTION_DAYS = 90
MAX_FILE = 20 * 1024 * 1024  # حد Bot API للتنزيل
URL_RE = re.compile(r"https?://\S+")

WELCOME = ("أهلًا بك في صندوق بلاغات «مرصد التحقق».\n"
           "أرسل الخبر أو الرابط أو الصورة أو التسجيل الذي تشك فيه، وسيصلك رقم متابعة.\n"
           "لا نحفظ منك إلا معرّف هذه المحادثة لنرسل لك النتيجة، ويُمحى بعد 90 يومًا.")


class TipError(Exception):
    pass


def _code(db: Session) -> str:
    while True:
        c = "T-" + secrets.token_hex(3).upper()
        if not db.scalar(select(Tip.id).where(Tip.code == c)):
            return c


def _download(token: str, file_id: str) -> tuple[bytes, str] | None:
    meta = alerts.tg_call(token, "getFile", file_id=file_id)
    path = (meta.get("result") or {}).get("file_path") if meta.get("ok") else None
    if not path or (meta["result"].get("file_size") or 0) > MAX_FILE:
        return None
    try:
        r = httpx.get(f"{alerts.tg_base()}/file/bot{token}/{path}", timeout=60)
        r.raise_for_status()
    except httpx.HTTPError:
        return None
    return r.content, path.rsplit("/", 1)[-1]


def _media_of(msg: dict) -> tuple[str, str] | None:
    if msg.get("photo"):
        return msg["photo"][-1]["file_id"], "image"
    for k, kind in (("video", "video"), ("voice", "audio"), ("audio", "audio"), ("video_note", "video")):
        if msg.get(k):
            return msg[k]["file_id"], kind
    doc = msg.get("document")
    if doc and (doc.get("mime_type") or "").split("/")[0] in ("image", "video", "audio"):
        return doc["file_id"], doc["mime_type"].split("/")[0]
    return None


def _store_tip(db: Session, token: str, msg: dict) -> Tip:
    text = (msg.get("text") or msg.get("caption") or "").strip()
    tip = Tip(code=_code(db), chat_ref=crypto.encrypt(str(msg["chat"]["id"])), text=text[:8000], urls=URL_RE.findall(text)[:10])
    media = _media_of(msg)
    if media:
        got = _download(token, media[0])
        if got:
            from marsad.labs import media as lab

            try:
                m = lab.ingest(db, got[0], got[1], origin="tip", run=False)
                tip.media_id, tip.media_kind = m.id, m.kind
            except lab.LabError:
                tip.note = "تعذّر قراءة الملف المرفق"
        else:
            tip.note = "الملف المرفق أكبر من المسموح أو تعذّر تنزيله"
    db.add(tip)
    db.flush()
    from marsad import tipline

    try:
        ours = [m for m in tipline.compute(db, tip) if m.get("kind") == "ours"]  # «يطابق حكمًا سابقًا»: الرد بضغطة المحرّر
    except Exception:  # noqa: BLE001 — المطابقة لا توقف استلام البلاغ
        ours = []
    hint = f" — يطابق حكمًا سابقًا (#{ours[0]['claim_id']})" if ours else ""
    db.add(Notification(kind="tip.new", text=f"📨 بلاغ جديد {tip.code}: {(text or tip.media_kind or 'ملف')[:120]}{hint}\n/tips"))
    return tip


def poll(db: Session) -> dict:
    """يقرأ رسائل البوت الجديدة مرة واحدة. يعيد عدد البلاغات وعمليات الربط."""
    token = alerts.tg_token(db)
    if not token:
        return {"tips": 0, "linked": 0}
    offset = int(get_setting(db, OFFSET, 0) or 0)
    args = {"timeout": 0, "allowed_updates": ["message"]}
    if offset:
        args["offset"] = offset + 1
    upd = alerts.tg_call(token, "getUpdates", **args)
    tips = linked = 0
    last = offset
    links = dict(get_setting(db, alerts.LINKS, {}) or {})
    for u in upd.get("result", []) if upd.get("ok") else []:
        uid = int(u.get("update_id") or 0)
        if uid <= offset:
            continue
        last = max(last, uid)
        msg = u.get("message") or {}
        if not msg.get("chat"):
            continue
        chat = msg["chat"]["id"]
        parts = (msg.get("text") or "").split()
        if parts and parts[0] == "/start":
            if len(parts) == 2 and parts[1] in links:
                user_id = links.pop(parts[1])["user_id"]
                for c in [c for c, v in links.items() if v["user_id"] == user_id]:
                    links.pop(c)
                chats = dict(get_setting(db, alerts.CHATS, {}) or {})
                chats[str(user_id)] = chat
                set_setting(db, alerts.CHATS, chats)
                set_setting(db, alerts.LINKS, links)
                db.flush()
                alerts.tg_call(token, "sendMessage", chat_id=chat, text="رُبط حسابك في «مرصد التحقق». ستصلك التنبيهات هنا.")
                linked += 1
            else:
                alerts.tg_call(token, "sendMessage", chat_id=chat, text=WELCOME)
            continue
        if msg.get("chat", {}).get("type", "private") != "private":
            continue  # البلاغات من المحادثات الخاصة فقط
        if not (msg.get("text") or msg.get("caption") or _media_of(msg)):
            continue
        tip = _store_tip(db, token, msg)
        tips += 1
        alerts.tg_call(token, "sendMessage", chat_id=chat,
                       text=f"وصل بلاغك، ورقم متابعته {tip.code}.\nسنرسل لك النتيجة هنا حين ينتهي التحقق.")
    if last != offset:
        set_setting(db, OFFSET, last)
    db.flush()
    return {"tips": tips, "linked": linked}


# ---------- عمل المحرّر ----------

def to_claim(db: Session, user: User, tip: Tip, text: str, reply: bool = True) -> Claim:
    from marsad.claims.core import create_claim

    if tip.status not in ("new",):
        raise TipError("عولج هذا البلاغ من قبل")
    c = create_claim(db, user, text or tip.text, origin="tip")
    c.meta = {**(c.meta or {}), "tip": tip.code}
    if tip.media_id:
        from marsad.models.claims import Evidence

        db.add(Evidence(claim_id=c.id, kind="file", title=f"مرفق البلاغ {tip.code}", note="أرسله المُبلِّغ", added_by=user.id,
                        data={"media_id": tip.media_id}))
    for u in tip.urls:
        from marsad.models.claims import Evidence

        db.add(Evidence(claim_id=c.id, kind="link", title=f"رابط من البلاغ {tip.code}", url=u[:1000], added_by=user.id))
    tip.status, tip.claim_id, tip.reply_on_verdict, tip.handled_by = "claim", c.id, reply, user.id
    record(db, user, "tip.claim", "tip", tip.code, {"status": "new"}, {"claim_id": c.id, "reply": reply})
    return c


def reject(db: Session, user: User, tip: Tip, note: str = "", reply_text: str = "") -> Tip:
    if tip.status != "new":
        raise TipError("عولج هذا البلاغ من قبل")
    tip.status, tip.note, tip.handled_by = "rejected", note[:2000], user.id
    if reply_text.strip():
        from marsad.observatory import privacy

        _send(db, tip, privacy.scrub(reply_text.strip()))  # لا رقم ولا حساب في أي رد يخرج من البرنامج
    record(db, user, "tip.reject", "tip", tip.code, {"status": "new"}, {"note": note})
    return tip


def _send(db: Session, tip: Tip, text: str) -> bool:
    if tip.channel == "web":  # بلاغ من النموذج العام: الرد يظهر في صفحة المتابعة، لا يُرسل إلى أي جهة
        tip.reply_text, tip.replied_at = text, utcnow()
        return True
    token = alerts.tg_token(db)
    if not token or not tip.chat_ref:
        return False
    try:
        chat = crypto.decrypt(tip.chat_ref)
    except ValueError:
        return False
    r = alerts.tg_call(token, "sendMessage", chat_id=int(chat) if chat.lstrip("-").isdigit() else chat, text=text)
    if r.get("ok"):
        tip.reply_text, tip.replied_at = text, utcnow()
        return True
    return False


# ---------- الرد على المبلّغ حين يُعتمد الحكم (قرار غيث D1) ----------
# الإعداد: «بضغطة المحرّر» (الافتراضي) أو «تلقائيًا بعد فحص الخصوصية». في الحالتين يمر النص بالقالب الواحد
# للمخارج العامة (public_out: الحقيقة أولًا، دون أرقام وحسابات، وبتجهيل الأسماء التي لم يُقرَّر فيها). وحين يُصحَّح
# حكم بعد أن وصل الرد، يُجهَّز رد تصحيح للبلاغ نفسه: بضغطة في الوضع اليدوي، ويُرسل في الوضع التلقائي.

REPLY_MODE = "tips.reply_mode"
REPLY_MODES = {"manual": "بضغطة المحرّر", "auto": "تلقائيًا بعد فحص الخصوصية"}


def reply_mode(db: Session) -> str:
    m = get_setting(db, REPLY_MODE, "manual")
    return m if m in REPLY_MODES else "manual"


def set_reply_mode(db: Session, user: User, mode: str) -> str:
    if mode not in REPLY_MODES:
        raise TipError("اختر: بضغطة المحرّر أو تلقائيًا بعد فحص الخصوصية")
    before = reply_mode(db)
    set_setting(db, REPLY_MODE, mode, user)
    record(db, user, "tip.reply_mode", "setting", REPLY_MODE, {"mode": before}, {"mode": mode})
    return mode


def reply_draft(db: Session, tip: Tip, c: Claim, v, kind: str = "result") -> str:
    """نص الرد للمبلّغ من القالب الواحد: الحكم والحقيقة أولًا، ثم ما يُتداول قصيرًا، ثم الرابط واسم الجهة."""
    from marsad.observatory import public_out

    o = public_out.build(db, c, v, auto=True)
    lines = ([f"تصحيح لنتيجة بلاغك {tip.code}:", o["correction"] or f"صار الحكم «{o['label_full']}»."] if kind == "correction"
             else [f"نتيجة التحقق من بلاغك {tip.code}: {o['label_full']}"])
    if o["truth"]:
        lines.append(o["truth"])
    lines.append(f"يُتداول: «{o['claim_short']}»")
    lines += o["links"][:1]
    lines.append(f"شكرًا لمساعدتك. — {o['org']}")
    return "\n".join(lines)


def _editors(db: Session) -> list[int]:
    from marsad.rbac.service import approvers

    return [u.id for u in approvers(db, "verdicts.approve")]


def _notify_editors(db: Session, tip: Tip, text: str) -> None:
    for uid in _editors(db):
        db.add(Notification(user_id=uid, kind="tip.reply", text=f"{text}\n/tips?tab=replies"))


def answer_verdicts(db: Session) -> int:
    """يجهّز الرد لأصحاب البلاغات التي اعتُمد حكمها أو صُحّح بعد الرد، ويرسله في الوضع التلقائي إن مرّ بفحص الخصوصية.
    يعيد عدد ما أُرسل."""
    from marsad.observatory import public_out

    mode = reply_mode(db)
    n = 0
    rows = db.scalars(select(Tip).where(Tip.status.in_(("claim", "answered")), Tip.reply_on_verdict.is_(True),
                                        Tip.claim_id.is_not(None))).all()
    for tip in rows:
        c = db.get(Claim, tip.claim_id)
        v = next((v for v in reversed(c.verdicts) if v.status == "approved"), None) if c else None
        if v is None:
            continue
        st = dict(tip.reply_state or {})
        sent_v = st.get("sent_verdict_id")
        if tip.replied_at is None and not sent_v:
            kind = "result"
        elif sent_v and sent_v != v.id and _changed(db, sent_v, v):
            kind = "correction"
        else:
            continue
        if st.get("verdict_id") == v.id and st.get("kind") == kind and st.get("status") in ("pending", "held", "skipped"):
            if not (mode == "auto" and st.get("status") == "held"):
                continue  # جاهز من قبل وينتظر المحرّر (أو قرر ألا يُرسل)
        text = reply_draft(db, tip, c, v, kind)
        st.update(kind=kind, verdict_id=v.id, text=text, status="pending", why="", at=utcnow().isoformat())
        if mode == "auto":
            pv = public_out.review(db, c, v)
            if pv["needs_review"]:
                if st.get("why") != "privacy":
                    _notify_editors(db, tip, f"⏸ رد البلاغ {tip.code} ينتظر: في نص الحكم أسماء لم يراجعها أحد. راجعها في «النشر ← فحص الخصوصية».")
                st.update(status="held", why="privacy")
            elif _send(db, tip, text):
                st.update(status="sent", sent_verdict_id=v.id, sent_at=utcnow().isoformat(), sent=[*st.get("sent", []), {"kind": kind, "verdict_id": v.id, "at": utcnow().isoformat(), "by": None}])
                tip.status = "answered"
                record(db, None, "tip.reply_sent", "tip", tip.code, None, {"kind": kind, "verdict_id": v.id, "auto": True})
                n += 1
            else:
                st.update(status="held", why="send")
        else:
            _notify_editors(db, tip, f"✉ رد جاهز لصاحب البلاغ {tip.code} ({'تصحيح' if kind == 'correction' else 'نتيجة'}): راجعه وأرسله بضغطة.")
        tip.reply_state = st
    return n


def _changed(db: Session, old_id: int, v) -> bool:
    from marsad.models.claims import Verdict

    old = db.get(Verdict, old_id)
    return old is None or (old.label, old.sublabel or "") != (v.label, v.sublabel or "")


def send_reply(db: Session, user: User, tip: Tip, text: str | None = None) -> Tip:
    """«أرسل»: المحرّر يرسل الرد الجاهز (أو نصه بعد تعديله). النص يمر بالحذف الآلي للأرقام والحسابات دائمًا."""
    from marsad.observatory import privacy

    st = dict(tip.reply_state or {})
    if st.get("status") not in ("pending", "held", "skipped"):
        raise TipError("لا رد جاهز لهذا البلاغ")
    if not tip.chat_ref and tip.channel != "web":
        raise TipError("لا يمكن الرد: مُحي معرّف محادثة المبلّغ بعد 90 يومًا")
    body = privacy.scrub((text if text is not None and text.strip() else st.get("text", "")).strip())
    if len(body) < 10:
        raise TipError("نص الرد قصير جدًا")
    if not _send(db, tip, body[:3500]):
        raise TipError("تعذّر الإرسال عبر تيليغرام. تأكد من رمز البوت ثم أعد المحاولة.")
    now = utcnow().isoformat()
    st.update(status="sent", text=body, sent_verdict_id=st.get("verdict_id"), sent_at=now,
              sent=[*st.get("sent", []), {"kind": st.get("kind"), "verdict_id": st.get("verdict_id"), "at": now, "by": user.id}])
    tip.reply_state, tip.status = st, "answered"
    record(db, user, "tip.reply_sent", "tip", tip.code, None, {"kind": st.get("kind"), "verdict_id": st.get("verdict_id"),
                                                                "edited": bool(text and text.strip() and text.strip() != st.get("text"))})
    return tip


def skip_reply(db: Session, user: User, tip: Tip) -> Tip:
    st = dict(tip.reply_state or {})
    if st.get("status") not in ("pending", "held"):
        raise TipError("لا رد جاهز لهذا البلاغ")
    st["status"] = "skipped"
    tip.reply_state = st
    record(db, user, "tip.reply_skip", "tip", tip.code, None, {"kind": st.get("kind"), "verdict_id": st.get("verdict_id")})
    return tip


def reply_queue(db: Session) -> list[dict]:
    rows = db.scalars(select(Tip).where(Tip.reply_state.is_not(None)).order_by(Tip.received_at.desc()).limit(300)).all()
    return [view(t) for t in rows if (t.reply_state or {}).get("status") in ("pending", "held")]


def purge(db: Session, now=None) -> int:
    """يمحو معرّفات المحادثات الأقدم من 90 يومًا (البلاغ نفسه يبقى دون صاحبه)."""
    cutoff = (now or utcnow()) - timedelta(days=RETENTION_DAYS)
    rows = db.scalars(select(Tip).where(Tip.received_at < cutoff, Tip.chat_ref.is_not(None))).all()
    for t in rows:
        t.chat_ref = None
    return len(rows)


def grouped(rows: list[dict]) -> list[dict]:
    """البلاغات المتشابهة التي وصلت خلال عشر دقائق صف واحد: «×37 بلاغًا متشابهًا خلال 10 دقائق — قد يكون إغراقًا منسّقًا»."""
    from marsad.core.arabic import count_ar

    heads = {r["id"]: r for r in rows}
    out = []
    for r in rows:
        g = r.get("group_id")
        if g and g in heads:
            h = heads[g]
            h.setdefault("group", {"count": 1, "ids": [h["id"]]})
            h["group"]["count"] += 1
            h["group"]["ids"].append(r["id"])
            continue
        out.append(r)
    for r in out:
        if r.get("group"):
            r["group"]["note"] = (f"×{r['group']['count']} — {count_ar(r['group']['count'], ('بلاغ', 'بلاغان', 'بلاغات', 'بلاغًا', False))} "
                                  "متشابهة خلال 10 دقائق — قد يكون إغراقًا منسّقًا")
    return out


def reject_group(db: Session, user: User, head: Tip, note: str = "") -> int:
    gid = head.group_id or head.id
    n = 0
    for t in db.scalars(select(Tip).where(Tip.status == "new", (Tip.id == gid) | (Tip.group_id == gid))):
        t.status, t.note, t.handled_by = "rejected", (note or "رُفض ضمن مجموعة بلاغات متشابهة (إغراق محتمل)")[:2000], user.id
        n += 1
    record(db, user, "tip.reject", "tip", head.code, {"status": "new"}, {"note": note, "group": gid, "count": n})
    return n


def view(t: Tip) -> dict:
    return {"id": t.id, "code": t.code, "text": t.text, "urls": t.urls, "media_id": t.media_id, "media_kind": t.media_kind,
            "status": t.status, "claim_id": t.claim_id, "reply_on_verdict": t.reply_on_verdict, "replied_at": t.replied_at.isoformat() if t.replied_at else None,
            "reply_text": t.reply_text, "note": t.note, "can_reply": t.chat_ref is not None or t.channel == "web", "received_at": t.received_at.isoformat(),
            "matches": len([m for m in (t.matches or []) if m.get("kind") == "ours"]), "reply": _reply_view(t), "group_id": t.group_id}


def _reply_view(t: Tip) -> dict | None:
    st = t.reply_state or {}
    if not st:
        return None
    why = {"privacy": "في نص الحكم أسماء لم يراجعها أحد", "send": "تعذّر الإرسال"}.get(st.get("why", ""), "")
    return {"kind": st.get("kind"), "kind_ar": "تصحيح" if st.get("kind") == "correction" else "نتيجة", "status": st.get("status"),
            "status_ar": {"pending": "جاهز للإرسال", "held": "متوقف", "sent": "أُرسل", "skipped": "لم يُرسل"}.get(st.get("status"), ""),
            "text": st.get("text", ""), "why": why, "sent": st.get("sent", []), "verdict_id": st.get("verdict_id")}
