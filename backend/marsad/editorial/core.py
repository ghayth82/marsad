"""العمل التحريري على الشائعة (J2، 24 ديسمبر):

- «ملاحظات داخلية»: نقاش الصحفي والمحرّر على البطاقة نفسها بدل مجموعات واتساب. @الاسم يصل تنبيهًا إلى صاحبه.
  لا تُصدَّر أبدًا (لا تدخل تقريرًا ولا «كيف تحققنا» ولا ما يصل إلى الشركاء)، وكل ملاحظة في السجل.
  «اطلب دليلًا إضافيًا»: تعود الشائعة إلى كاتب الاقتراح بطلب واضح، دون رفض رسمي للحكم.
- «سجل الاعتراضات»: من اعترض ومتى وبأي قناة، والمهلة المعلنة للرد، والنتيجة. «مقبول» يفتح مسار التصحيح،
  و«مرفوض» بسبب مكتوب. يُعدّ في صفحة الشفافية والتقرير السنوي.
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from marsad.audit import record
from marsad.db import utcnow
from marsad.models import User
from marsad.models.claims import Appeal, Claim, ClaimNote
from marsad.models.engines import Notification
from marsad.rbac.service import get_setting, has_permission
from marsad.text import clean_input, normalize_ar

APPEAL_DAYS_KEY = "appeals.days"
DEFAULT_APPEAL_DAYS = 7
APPEAL_STATUS_AR = {"open": "مفتوح", "upheld": "مقبول (يُصحَّح الحكم)", "rejected": "مرفوض"}
CHANNELS = ["البريد", "الهاتف", "مواقع التواصل", "الموقع", "بلاغ تيليغرام", "رسالة رسمية", "أخرى"]


class EditorialError(ValueError):
    pass


def _name(u: User | None) -> str:
    return "" if u is None else (u.full_name or u.email.split("@")[0])


# ---------- الملاحظات الداخلية ----------

def mentioned(db: Session, body: str, exclude: int | None = None) -> list[User]:
    """@الاسم في النص ← المستخدمون: بالاسم الكامل أو أوله أو بداية البريد، بعد التوحيد («@سارة» تجد «سارة الخطيب»)."""
    tags = [normalize_ar(t) for t in re.findall(r"@([\w\u0600-\u06FF.\-]+(?:[ _][\w\u0600-\u06FF]+)?)", body or "")]
    if not tags:
        return []
    out: list[User] = []
    users = list(db.scalars(select(User).where(User.is_active.is_(True))))
    for t in tags:
        t1 = t.replace("_", " ")
        for cand in dict.fromkeys([t1, t1.split()[0]]):  # «@سارة الخطيب» أو «@سارة راجعي…» (الكلمة الثانية ليست من الاسم)
            hit = [u for u in users if u.id != exclude and cand in {normalize_ar(u.full_name or ""), normalize_ar(u.email.split("@")[0])}]
            if not hit and " " not in cand:  # الاسم الأول وحده، إن لم يشترك فيه اثنان
                first = [u for u in users if u.id != exclude and (normalize_ar(u.full_name or "").split() or [""])[0] == cand]
                hit = first if len(first) == 1 else []
            if hit:
                out += [u for u in hit if u not in out]
                break
    return out


def note_view(db: Session, n: ClaimNote, names: dict[int, str]) -> dict:
    return {"id": n.id, "body": n.body, "kind": n.kind, "author": names.get(n.author_id, ""), "author_id": n.author_id,
            "mentions": [names.get(i, "") for i in (n.mentions or [])], "at": n.created_at.isoformat()}


def notes(db: Session, c: Claim) -> list[dict]:
    rows = list(db.scalars(select(ClaimNote).where(ClaimNote.claim_id == c.id).order_by(ClaimNote.id)))
    ids = {n.author_id for n in rows} | {i for n in rows for i in (n.mentions or [])}
    names = {u.id: _name(u) for u in db.scalars(select(User).where(User.id.in_(ids or {-1})))}
    return [note_view(db, n, names) for n in rows]


def add_note(db: Session, user: User, c: Claim, body: str, request_evidence: bool = False) -> ClaimNote:
    body = clean_input(body, multiline=True)[:5000]
    if len(body) < 2:
        raise EditorialError("اكتب الملاحظة.")
    who = mentioned(db, body, exclude=user.id)
    n = ClaimNote(claim_id=c.id, author_id=user.id, body=body, kind="evidence_request" if request_evidence else "note",
                  mentions=[u.id for u in who])
    db.add(n)
    db.flush()
    link = f"\n/claims/{c.id}"
    short = " ".join(c.text.split())[:100]
    for u in who:
        db.add(Notification(user_id=u.id, kind="claim.mention", text=f"💬 ذكرك {_name(user)} في ملاحظة على «{short}»: {body[:200]}{link}"))
    if request_evidence:
        # يعود الطلب إلى كاتب آخر اقتراح ينتظر (أو المُسند إليه)، دون رفض الحكم
        pending = [v for v in c.verdicts if v.status == "proposed"]
        target = pending[-1].author_id if pending else c.assignee_id
        if target and target != user.id and target not in {u.id for u in who}:
            db.add(Notification(user_id=target, kind="claim.evidence_request",
                                text=f"📎 طلب {_name(user)} دليلًا إضافيًا على «{short}»: {body[:200]}{link}"))
        c.meta = {**(c.meta or {}), "evidence_requested": {"by": user.id, "at": utcnow().isoformat(), "note_id": n.id}}
    record(db, user, "claim.request_evidence" if request_evidence else "claim.note", "claim", str(c.id), None,
           {"note_id": n.id, "mentions": [u.id for u in who]})
    return n


# ---------- الاعتراضات ----------

def appeal_days(db: Session) -> int:
    try:
        return max(1, min(90, int(get_setting(db, APPEAL_DAYS_KEY, DEFAULT_APPEAL_DAYS) or DEFAULT_APPEAL_DAYS)))
    except (TypeError, ValueError):
        return DEFAULT_APPEAL_DAYS


def appeal_view(db: Session, a: Appeal, names: dict[int, str] | None = None, show_contact: bool = False) -> dict:
    names = names or {}
    now = utcnow()
    due = a.due_at if a.due_at is None or a.due_at.tzinfo else a.due_at.replace(tzinfo=now.tzinfo)
    c = db.get(Claim, a.claim_id)
    return {"id": a.id, "claim_id": a.claim_id, "claim": (c.text[:200] if c else ""), "complainant": a.complainant,
            "contact": a.contact if show_contact else ("محفوظة" if a.contact else ""), "channel": a.channel, "text": a.text,
            "received_at": a.received_at.isoformat(), "due_at": due.isoformat() if due else None,
            "overdue": bool(a.status == "open" and due and due < now), "status": a.status,
            "status_ar": APPEAL_STATUS_AR.get(a.status, a.status), "outcome": a.outcome, "legal": a.legal,
            "decided_by": names.get(a.decided_by, ""), "decided_at": a.decided_at.isoformat() if a.decided_at else None,
            "link": f"/claims/{a.claim_id}"}


def add_appeal(db: Session, user: User, c: Claim, data: dict) -> Appeal:
    text = clean_input(data.get("text", ""), multiline=True)[:5000]
    if len(text) < 5:
        raise EditorialError("اكتب نص الاعتراض أو ملخصه.")
    channel = clean_input(data.get("channel", ""))[:40]
    received = data.get("received_at") or utcnow()
    if isinstance(received, str):
        try:
            received = datetime.fromisoformat(received)
        except ValueError:
            raise EditorialError("تاريخ الاستلام غير مفهوم.") from None
    if received.tzinfo is None:
        from zoneinfo import ZoneInfo

        received = received.replace(tzinfo=ZoneInfo("Asia/Amman"))
    a = Appeal(claim_id=c.id, complainant=clean_input(data.get("complainant", ""))[:300], contact=clean_input(data.get("contact", ""))[:300],
               channel=channel, text=text, received_at=received, due_at=received + timedelta(days=appeal_days(db)),
               legal=bool(data.get("legal")), created_by=user.id)
    db.add(a)
    db.flush()
    record(db, user, "appeal.create", "claim", str(c.id), None, {"appeal_id": a.id, "channel": channel, "legal": a.legal})
    return a


def decide(db: Session, user: User, a: Appeal, outcome: str, note: str) -> Appeal:
    if not has_permission(user, "verdicts.approve"):
        raise EditorialError("يقرر في الاعتراض محرّر يعتمد الأحكام.")
    if outcome not in ("upheld", "rejected"):
        raise EditorialError("اختر: «مقبول» أو «مرفوض».")
    note = clean_input(note, multiline=True)[:3000]
    if outcome == "rejected" and len(note) < 5:
        raise EditorialError("اكتب سبب رفض الاعتراض (يُحفظ ويُرد به على صاحبه).")
    before = {"status": a.status}
    a.status, a.outcome, a.decided_by, a.decided_at = outcome, note, user.id, utcnow()
    record(db, user, "appeal.decide", "claim", str(a.claim_id), before, {"appeal_id": a.id, "status": outcome})
    return a


def summary(db: Session, year: int | None = None) -> dict:
    """الأعداد لصفحة الشفافية والتقرير السنوي: كم اعتراضًا، وكم قُبل فصُحّح الحكم، وكم رُفض، وكم تجاوز المهلة."""
    q = select(Appeal.status, func.count(Appeal.id))
    if year:
        q = q.where(func.extract("year", Appeal.received_at) == year)
    counts = dict(db.execute(q.group_by(Appeal.status)).all())
    now = utcnow()
    oq = select(func.count(Appeal.id)).where(Appeal.status == "open", Appeal.due_at < now)
    if year:
        oq = oq.where(func.extract("year", Appeal.received_at) == year)
    return {"total": sum(counts.values()), "open": counts.get("open", 0), "upheld": counts.get("upheld", 0),
            "rejected": counts.get("rejected", 0), "overdue": db.scalar(oq) or 0, "days": appeal_days(db)}
