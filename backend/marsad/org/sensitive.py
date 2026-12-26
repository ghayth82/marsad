"""العمليات الحساسة: تنبيه بقية المدراء والمحرّرين، وموجز أسبوعي «من رأى ماذا»، وموافقة شخص ثانٍ (اختيارية).

- alert(): كل عملية حساسة تصل تنبيهًا موجّهًا إلى كل مدير ومحرّر آخر (لا إلى من فعلها)، وتبقى في سجل العمليات.
- الموافقة الثانية: يفعّلها المدير لكل عملية على حدة من «الإدارة ← الأمان». حين تكون مفعّلة لا تُنفَّذ العملية فورًا،
  بل تُسجَّل طلبًا ينتظر شخصًا ثانيًا (مديرًا أو محرّرًا غير صاحب الطلب) يوافق عليه أو يرفضه. بعد الموافقة يعيد صاحب
  الطلب العملية نفسها خلال يوم فتُنفَّذ مرة واحدة (فما يظهر مرة واحدة، كالرمز، يصل إليه هو لا إلى من وافق).
- digest(): ما جرى من عمليات حساسة في الأيام الأخيرة، بأسماء من فعلها.
"""

from __future__ import annotations

import hashlib
import json
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from marsad.audit import record
from marsad.db import utcnow
from marsad.models import AuditLog, User
from marsad.models.engines import Notification
from marsad.models.org import ApprovalRequest

SETTING = "security.second_approver"
WATCH_PERMS = ("system.manage", "users.manage", "verdicts.approve")

# العمليات الحساسة التي تصل تنبيهًا وتظهر في الموجز الأسبوعي (اسم سجل العمليات ← وصفها)
SENSITIVE = {
    "senders.grant": "منح «رؤية أرقام المرسلين»",
    "sender.reveal": "كشف رقم مرسل",
    "pdpl.number_search": "بحث برقم هاتف في طلب صاحب بيانات",
    "api.token.create": "إنشاء رمز وصول للأنظمة الخارجية",
    "api.webhook.create": "إضافة Webhook",
    "privacy.cloud_unblock": "السماح بإرسال بيانات التحقيقات إلى خدمات سحابية",
    "export.large": "تصدير كبير",
    "vault.unlock_off_hours": "فتح دفتر المصادر خارج ساعات العمل",
    "federation.token_add": "رمز موجز لشريك",
    "security.second_approver": "تغيير قاعدة الموافقة الثانية",
    "updates.trust": "تغيير مفتاح توقيع التحديثات أو قناة الإصدارات",
}
# ما يمكن أن يحتاج موافقة شخص ثانٍ (مطفأ افتراضيًا)
SECOND = {"senders.grant": SENSITIVE["senders.grant"], "api.token.create": SENSITIVE["api.token.create"],
          "privacy.cloud_unblock": SENSITIVE["privacy.cloud_unblock"], "updates.trust": SENSITIVE["updates.trust"]}
EXPORT_ROWS = 1000  # تصدير بأكثر من هذا العدد من الصفوف يُعدّ «تصديرًا كبيرًا»
WORK_HOURS = (7, 20)  # بتوقيت عمّان

class NeedsApproval(Exception):
    """العملية سُجّلت طلبًا ينتظر موافقة ثانية؛ الرسالة للواجهة."""

    def __init__(self, req: ApprovalRequest):
        self.req = req
        super().__init__(f"سُجّل طلبك «{req.summary}» وينتظر موافقة شخص ثانٍ (مدير أو محرّر). يصله تنبيه الآن.")


class ApprovalError(Exception):
    pass


def accepted(e: NeedsApproval):
    """جواب الواجهة حين سُجّلت العملية طلبًا: 202 ومعه الرسالة ورقم الطلب."""
    from fastapi.responses import JSONResponse

    return JSONResponse(status_code=202, content={"pending_approval": True, "request_id": e.req.id, "message": str(e)})


def _name(u) -> str:
    return (getattr(u, "full_name", "") or getattr(u, "email", "") or "النظام") if u is not None else "النظام"


def watchers(db: Session, exclude: int | None = None) -> list[User]:
    from marsad.rbac.service import effective_permissions

    return [u for u in db.scalars(select(User).where(User.is_active.is_(True)))
            if u.id != exclude and set(WATCH_PERMS) & effective_permissions(u)]


def alert(db: Session, actor, action: str, text: str) -> int:
    """تنبيه موجّه لكل مدير ومحرّر آخر. يُرجع عدد من وصلهم."""
    n = 0
    who = _name(actor)
    for u in watchers(db, getattr(actor, "id", None)):
        db.add(Notification(user_id=u.id, kind="security.sensitive", text=f"عملية حساسة — {who}: {text} /admin/security"))
        n += 1
    return n


def settings(db: Session) -> dict:
    from marsad.rbac.service import get_setting

    raw = get_setting(db, SETTING, {}) or {}
    return {k: bool(raw.get(k)) for k in SECOND}


def set_settings(db: Session, actor: User, value: dict) -> dict:
    from marsad.rbac.service import set_setting

    before = settings(db)
    after = {k: bool(value.get(k, before[k])) for k in SECOND}
    if before == after:
        return after
    turning_off = [k for k in SECOND if before[k] and not after[k]]
    if turning_off and len(watchers(db, actor.id)) >= 1:
        # إطفاء الموافقة الثانية نفسه يحتاج موافقة ثانية، وإلا فهي بلا معنى
        req = request(db, actor, SETTING, "إطفاء الموافقة الثانية على: " + "، ".join(SECOND[k] for k in turning_off),
                      {"value": after}, "")
        raise NeedsApproval(req)
    set_setting(db, SETTING, after, actor)
    alert(db, actor, SETTING, "غيّر قاعدة الموافقة الثانية: " + "، ".join(f"{SECOND[k]} {'تحتاج' if after[k] else 'لا تحتاج'}"
                                                                       for k in SECOND if before[k] != after[k]))
    return after


def needs_second(db: Session, action: str, actor=None) -> bool:
    """تحتاج موافقة ثانية إن فعّلها المدير ووُجد شخص ثانٍ يستطيع الموافقة (وإلا لا تتوقف غرفة أخبار بشخص واحد)."""
    return settings(db).get(action, False) and bool(watchers(db, getattr(actor, "id", None)))


def request(db: Session, actor: User, action: str, summary: str, payload: dict, reason: str) -> ApprovalRequest:
    r = ApprovalRequest(action=action, summary=summary[:400], payload=payload, reason=(reason or "")[:2000],
                        requested_by=actor.id, status="pending")
    db.add(r)
    db.flush()
    record(db, actor, "approval.request", "approval", str(r.id), None, {"action": action, "summary": r.summary})
    for u in watchers(db, actor.id):
        db.add(Notification(user_id=u.id, kind="security.approval",
                            text=f"{_name(actor)} يطلب موافقتك: {r.summary}. وافق أو ارفض من /admin/security"))
    return r


def _key(action: str, payload: dict) -> str:
    return hashlib.sha256((action + json.dumps(payload, sort_keys=True, ensure_ascii=False, default=str)).encode()).hexdigest()[:32]


def gate(db: Session, actor: User, action: str, summary: str, payload: dict, reason: str = "") -> None:
    """يرفع NeedsApproval إن كانت العملية تحتاج موافقة ثانية ولم يوافق عليها أحد بعد؛ وإلا يعود فتُنفَّذ كالمعتاد.
    الموافقة تُستعمل مرة واحدة، خلال يوم، للعملية نفسها بالتفاصيل نفسها ولصاحب الطلب نفسه."""
    if not needs_second(db, action, actor):
        return
    k = _key(action, payload)
    since = utcnow() - timedelta(days=1)
    for r in db.scalars(select(ApprovalRequest).where(ApprovalRequest.action == action, ApprovalRequest.requested_by == actor.id,
                                                      ApprovalRequest.status.in_(("approved", "pending")))):
        if (r.payload or {}).get("_key") != k:
            continue
        if r.status == "approved" and r.decided_at is not None and _aware(r.decided_at) >= since:
            r.status = "done"
            record(db, actor, "approval.used", "approval", str(r.id), None, {"action": action})
            return
        if r.status == "pending":
            raise NeedsApproval(r)
    raise NeedsApproval(request(db, actor, action, summary, {**payload, "_key": k}, reason))


def _aware(t):
    from datetime import timezone

    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def can_decide(user: User) -> bool:
    from marsad.rbac.service import effective_permissions

    return bool(set(WATCH_PERMS) & effective_permissions(user))


def decide(db: Session, approver: User, rid: int, approve: bool, note: str = "") -> ApprovalRequest:
    r = db.get(ApprovalRequest, rid)
    if r is None or r.status != "pending":
        raise ApprovalError("الطلب غير موجود أو حُسم من قبل")
    if r.requested_by == approver.id:
        raise ApprovalError("لا يوافق صاحب الطلب على طلبه: يحتاج شخصًا ثانيًا")
    if not can_decide(approver):
        raise ApprovalError("الموافقة لمدير أو محرّر")
    r.decided_by, r.decided_at = approver.id, utcnow()
    if approve:
        if r.action == SETTING:
            from marsad.rbac.service import set_setting

            set_setting(db, SETTING, r.payload.get("value") or {}, approver)
            r.status = "done"
        else:
            r.status = "approved"  # ينفّذها صاحبها بإعادتها (gate)
    else:
        r.status = "rejected"
    record(db, approver, "approval.decide", "approval", str(r.id), None,
           {"action": r.action, "approved": approve, "note": (note or "")[:300]})
    if r.requested_by:
        db.add(Notification(user_id=r.requested_by, kind="security.approval",
                            text=f"{'وافق' if approve else 'رفض'} {_name(approver)} على طلبك: {r.summary}"
                                 + (". أعد العملية الآن (خلال يوم) لتُنفَّذ." if r.status == "approved" else "")))
    return r


def view(db: Session, r: ApprovalRequest) -> dict:
    who = {u.id: _name(u) for u in db.scalars(select(User).where(User.id.in_([x for x in (r.requested_by, r.decided_by) if x])))}
    return {"id": r.id, "action": r.action, "action_ar": SENSITIVE.get(r.action, r.action), "summary": r.summary, "reason": r.reason,
            "status": r.status, "requested_by": who.get(r.requested_by, ""), "requested_by_id": r.requested_by,
            "decided_by": who.get(r.decided_by, ""), "created_at": r.created_at.isoformat(),
            "decided_at": r.decided_at.isoformat() if r.decided_at else None}


def pending(db: Session) -> list[ApprovalRequest]:
    return list(db.scalars(select(ApprovalRequest).where(ApprovalRequest.status == "pending").order_by(ApprovalRequest.id.desc())))


def recent(db: Session, limit: int = 30) -> list[ApprovalRequest]:
    return list(db.scalars(select(ApprovalRequest).order_by(ApprovalRequest.id.desc()).limit(limit)))


# ---------- الموجز ----------

def digest(db: Session, days: int = 7) -> dict:
    """«من رأى ماذا»: العمليات الحساسة في آخر الأيام، بأسماء من فعلها."""
    since = utcnow() - timedelta(days=days)
    rows = db.scalars(select(AuditLog).where(AuditLog.at >= since, AuditLog.action.in_(list(SENSITIVE)))
                      .order_by(AuditLog.id.desc()).limit(500)).all()
    names = {u.id: _name(u) for u in db.scalars(select(User))}
    by: dict[str, dict[str, int]] = {}
    for a in rows:
        who = names.get(a.actor_id, "النظام")
        by.setdefault(who, {})
        by[who][SENSITIVE[a.action]] = by[who].get(SENSITIVE[a.action], 0) + 1
    return {"days": days, "total": len(rows), "by_person": [{"name": k, "actions": v} for k, v in sorted(by.items())],
            "rows": [{"at": a.at.isoformat(), "who": names.get(a.actor_id, "النظام"), "action": SENSITIVE[a.action],
                      "target": f"{a.target_type} {a.target_id}".strip()} for a in rows[:100]]}


DIGEST_KEY = "security.digest_sent"


def weekly(db: Session, now=None) -> bool:
    """يرسل الموجز مرة في الأسبوع لكل مدير ومحرّر (العامل يستدعيه)، إن جرى شيء."""
    from marsad.audit import quiet_setting
    from marsad.rbac.service import get_setting

    now = now or utcnow()
    last = get_setting(db, DIGEST_KEY, "") or ""
    if last and last >= (now - timedelta(days=7)).isoformat():
        return False
    d = digest(db, 7)
    quiet_setting(db, DIGEST_KEY, now.isoformat())
    if not d["total"]:
        return False
    lines = "؛ ".join(f"{p['name']}: " + "، ".join(f"{k} ({v})" for k, v in p["actions"].items()) for p in d["by_person"])
    for u in watchers(db):
        db.add(Notification(user_id=u.id, kind="security.digest", text=f"من رأى ماذا هذا الأسبوع — {lines} /admin/security"[:2000]))
    return True


def off_hours(now=None) -> bool:
    from zoneinfo import ZoneInfo

    h = (now or utcnow()).astimezone(ZoneInfo("Asia/Amman")).hour
    return not (WORK_HOURS[0] <= h < WORK_HOURS[1])
