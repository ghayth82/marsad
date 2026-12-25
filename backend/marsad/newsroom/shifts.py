"""المناوبات (N4) وتسليمها (B9).

- جدول أسبوعي بسيط: لكل شخص فترات (يوم، من، إلى) بتوقيت غرفة الأخبار، وإجازات بتاريخين.
- «المناوب الآن»: من فترته جارية وليس في إجازة. التنبيهات العاجلة (انتشار سريع، تجاوز مهلة، اقتراب مهلة)
  تصله حتى في ساعات هدوئه؛ غيرها يتبع إعداداته.
- تحذير حين لا يكون في المناوبة معتمِد للأحكام خلال الساعات الاثنتي عشرة القادمة.
- التسليم: ما بقي مفتوحًا عند المسلِّم فعلًا (شائعات مُسندة بمهلها، اقتراحات تنتظر الاعتماد، اعتراضات وبلاغات لم يُرد عليها)
  مع ملاحظته للمناوب التالي. يبقى في بطاقة المستلِم حتى يضغط «استلمتُ».
"""

from __future__ import annotations

from datetime import date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from marsad.audit import record
from marsad.db import utcnow
from marsad.models import User
from marsad.models.claims import Appeal, Claim, Verdict
from marsad.models.newsroom import Handoff, ShiftSlot
from marsad.newsroom.common import NewsroomError, names, tz
from marsad.rbac.service import effective_permissions

DAYS = ["الاثنين", "الثلاثاء", "الأربعاء", "الخميس", "الجمعة", "السبت", "الأحد"]
DUTY_KINDS = ("rumor.spike", "rumor.return", "workflow.overdue", "workflow.soon", "campaign")
OPEN = ("assigned", "investigating", "proposed")


def _hm(m: int) -> str:
    return f"{m // 60:02d}:{m % 60:02d}"


def parse_hm(s: str) -> int:
    try:
        h, m = (int(x) for x in str(s).split(":"))
    except ValueError:
        raise NewsroomError("اكتب الوقت ساعة ودقيقة (مثل 08:00).") from None
    if not (0 <= h <= 24 and 0 <= m < 60) or h * 60 + m > 1440:
        raise NewsroomError("الوقت بين 00:00 و24:00.")
    return h * 60 + m


def slot_view(s: ShiftSlot, who: dict[int, str]) -> dict:
    base = {"id": s.id, "user_id": s.user_id, "user": who.get(s.user_id, ""), "kind": s.kind, "note": s.note}
    if s.kind == "leave":
        return {**base, "date_from": s.date_from, "date_to": s.date_to}
    return {**base, "weekday": s.weekday, "day": DAYS[s.weekday % 7], "start": _hm(s.start_min), "end": _hm(s.end_min)}


def roster(db: Session) -> dict:
    slots = db.scalars(select(ShiftSlot).order_by(ShiftSlot.kind, ShiftSlot.weekday, ShiftSlot.start_min)).all()
    who = names(db, {s.user_id for s in slots})
    now = utcnow()
    return {"slots": [slot_view(s, who) for s in slots if s.kind == "slot"],
            "leave": [slot_view(s, who) for s in slots if s.kind == "leave"],
            "days": DAYS, "on_duty": [{"id": u.id, "name": u.full_name or u.email} for u in on_duty(db, now)],
            "gap": coverage_gap(db, now)}


def add_slot(db: Session, actor: User, body: dict) -> ShiftSlot:
    u = db.get(User, int(body.get("user_id") or 0))
    if u is None or not u.is_active:
        raise NewsroomError("اختر شخصًا نشطًا.")
    if body.get("kind") == "leave":
        try:
            a, b = date.fromisoformat(body.get("date_from", "")), date.fromisoformat(body.get("date_to") or body.get("date_from", ""))
        except ValueError:
            raise NewsroomError("اكتب تاريخ بداية الإجازة ونهايتها.") from None
        if b < a:
            raise NewsroomError("نهاية الإجازة قبل بدايتها.")
        s = ShiftSlot(user_id=u.id, kind="leave", date_from=a.isoformat(), date_to=b.isoformat(), note=str(body.get("note", ""))[:300])
    else:
        wd = int(body.get("weekday", 0))
        if not 0 <= wd <= 6:
            raise NewsroomError("اختر يومًا.")
        a, b = parse_hm(body.get("start", "")), parse_hm(body.get("end", ""))
        if a == b:
            raise NewsroomError("بداية المناوبة ونهايتها متساويتان.")
        s = ShiftSlot(user_id=u.id, kind="slot", weekday=wd, start_min=a, end_min=b, note=str(body.get("note", ""))[:300])
    db.add(s)
    db.flush()
    record(db, actor, "shift.add", "shift", str(s.id), None, {"user_id": u.id, "kind": s.kind})
    return s


def remove_slot(db: Session, actor: User, sid: int) -> None:
    s = db.get(ShiftSlot, sid)
    if s is None:
        raise NewsroomError("غير موجود")
    record(db, actor, "shift.remove", "shift", str(sid), {"user_id": s.user_id, "kind": s.kind}, None)
    db.delete(s)


def _covers(s: ShiftSlot, local: datetime) -> bool:
    m = local.hour * 60 + local.minute
    wd = local.weekday()
    if s.start_min < s.end_min:
        return s.weekday == wd and s.start_min <= m < s.end_min
    # فترة تعبر منتصف الليل
    return (s.weekday == wd and m >= s.start_min) or ((s.weekday + 1) % 7 == wd and m < s.end_min)


def on_duty(db: Session, now: datetime | None = None) -> list[User]:
    now = now or utcnow()
    local = now.astimezone(tz(db))
    today = local.date().isoformat()
    slots = db.scalars(select(ShiftSlot)).all()
    away = {s.user_id for s in slots if s.kind == "leave" and s.date_from <= today <= (s.date_to or s.date_from)}
    ids = {s.user_id for s in slots if s.kind == "slot" and s.user_id not in away and _covers(s, local)}
    if not ids:
        return []
    return [u for u in db.scalars(select(User).where(User.id.in_(ids), User.is_active.is_(True)))]


def is_on_duty(db: Session, user: User, now: datetime | None = None) -> bool:
    return any(u.id == user.id for u in on_duty(db, now))


def coverage_gap(db: Session, now: datetime | None = None, hours: int = 12) -> dict | None:
    """أول ساعة في الساعات القادمة لا معتمِد للأحكام فيها مناوبًا. لا شيء إن لم يُملأ الجدول أصلًا."""
    if not db.scalars(select(ShiftSlot.id).where(ShiftSlot.kind == "slot")).first():
        return None
    now = now or utcnow()
    for h in range(hours):
        t = now + timedelta(hours=h)
        if not any("verdicts.approve" in effective_permissions(u) for u in on_duty(db, t)):
            return {"at": t.isoformat(), "hours": h,
                    "text": "لا محرّر يعتمد الأحكام في المناوبة " + ("الآن." if h == 0 else f"بعد {h} ساعة.")}
    return None


# ---------- التسليم ----------

def snapshot(db: Session, user: User) -> dict:
    """ما بقي مفتوحًا عند هذا الشخص فعلًا، لا جملة ثابتة."""
    from marsad.models.tools import Tip

    claims = db.scalars(select(Claim).where(Claim.assignee_id == user.id, Claim.status.in_(OPEN))
                        .order_by(Claim.due_at.is_(None), Claim.due_at)).all()
    props = db.scalars(select(Verdict).where(Verdict.author_id == user.id, Verdict.status == "proposed")).all()
    appeals = db.scalars(select(Appeal).where(Appeal.status == "open", Appeal.created_by == user.id)).all()
    tips = db.scalars(select(Tip).where(Tip.handled_by == user.id, Tip.status == "claim", Tip.replied_at.is_(None))).all()
    return {
        "claims": [{"id": c.id, "text": c.text[:160], "priority": c.priority, "status": c.status,
                    "due_at": c.due_at.isoformat() if c.due_at else None} for c in claims],
        "proposals": [{"claim_id": v.claim_id, "label": v.label} for v in props],
        "appeals": [{"id": a.id, "claim_id": a.claim_id, "due_at": a.due_at.isoformat() if a.due_at else None} for a in appeals],
        "tips": [{"code": t.code, "claim_id": t.claim_id} for t in tips],
    }


def snapshot_lines(snap: dict, tzinfo) -> list[str]:
    from marsad.core.arabic import date_ar

    def when(s):
        if not s:
            return "دون مهلة"
        d = datetime.fromisoformat(s).astimezone(tzinfo)
        return f"المهلة {date_ar(d)} {d.strftime('%H:%M')}"

    pr = {"urgent": "عاجل", "high": "مهم", "normal": "عادي"}
    out = [f"شائعة #{c['id']} ({pr.get(c['priority'], c['priority'])}، {when(c['due_at'])}): {c['text']}" for c in snap.get("claims", [])]
    out += [f"حكم مقترح «{p['label']}» على الشائعة #{p['claim_id']} ينتظر الاعتماد" for p in snap.get("proposals", [])]
    out += [f"اعتراض على الشائعة #{a['claim_id']} لم يُرد عليه ({when(a['due_at'])})" for a in snap.get("appeals", [])]
    out += [f"بلاغ {t['code']} لم يُرد على صاحبه بعد" for t in snap.get("tips", [])]
    return out


def create_handoff(db: Session, user: User, note: str, to_user_id: int | None = None) -> Handoff:
    from marsad.text import clean_input

    to = db.get(User, to_user_id) if to_user_id else None
    if to_user_id and (to is None or not to.is_active):
        raise NewsroomError("المستلِم غير موجود أو موقوف.")
    h = Handoff(author_id=user.id, to_user_id=to.id if to else None, note=clean_input(note or "", multiline=True)[:4000],
                snapshot=snapshot(db, user))
    db.add(h)
    db.flush()
    record(db, user, "handoff.create", "handoff", str(h.id), None, {"to": h.to_user_id, "open": sum(len(v) for v in h.snapshot.values())})
    from marsad.models.engines import Notification

    targets = [to] if to else [u for u in on_duty(db) if u.id != user.id]
    for t in targets:
        db.add(Notification(user_id=t.id, kind="handoff.new",
                            text=f"🔁 تسليم مناوبة من {user.full_name or user.email}: اضغط «استلمتُ» من الرئيسية.\n/my-day"))
    return h


def receive(db: Session, user: User, hid: int) -> Handoff:
    h = db.get(Handoff, hid)
    if h is None:
        raise NewsroomError("غير موجود")
    if h.received_at is not None:
        raise NewsroomError("استُلم من قبل.")
    if h.to_user_id and h.to_user_id != user.id:
        raise NewsroomError("هذا التسليم لزميل آخر.")
    h.received_by, h.received_at = user.id, utcnow()
    record(db, user, "handoff.receive", "handoff", str(h.id))
    return h


def handoff_view(db: Session, h: Handoff) -> dict:
    who = names(db, {h.author_id, h.to_user_id, h.received_by})
    return {"id": h.id, "author": who.get(h.author_id, ""), "author_id": h.author_id, "to": who.get(h.to_user_id, ""),
            "to_user_id": h.to_user_id, "note": h.note, "snapshot": h.snapshot, "lines": snapshot_lines(h.snapshot, tz(db)),
            "created_at": h.created_at.isoformat(), "received_by": who.get(h.received_by, ""),
            "received_at": h.received_at.isoformat() if h.received_at else None}


def pending_for(db: Session, user: User) -> list[dict]:
    """تسليمات تنتظر «استلمتُ» من هذا الشخص: الموجّهة إليه، أو غير الموجّهة لأحد وهو مناوب الآن."""
    since = utcnow() - timedelta(days=3)
    rows = db.scalars(select(Handoff).where(Handoff.received_at.is_(None), Handoff.created_at >= since,
                                            Handoff.author_id != user.id).order_by(Handoff.id.desc())).all()
    duty = None
    out = []
    for h in rows:
        if h.to_user_id == user.id:
            out.append(handoff_view(db, h))
        elif h.to_user_id is None:
            duty = is_on_duty(db, user) if duty is None else duty
            if duty or "verdicts.approve" in effective_permissions(user):
                out.append(handoff_view(db, h))
    return out
