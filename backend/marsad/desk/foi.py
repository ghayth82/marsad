"""طلبات الحصول على المعلومات: الجهة والموضوع وتاريخ التقديم والمهلة القانونية والحالة والرد ومرفقاته.

- المهلة الافتراضية 30 يومًا (تُعدَّل لكل طلب، والافتراضي يغيّره المدير).
- تذكير لصاحب الطلب قبل انتهاء المهلة بأيام (افتراضيًا 5)، وآخر عند التأخر، مرة واحدة لكل منهما (مهمة يومية).
- الطلب الذي فات موعده دون رد يصير «متأخر» تلقائيًا.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from marsad.db import utcnow
from marsad.models import User
from marsad.models.desk import InfoRequest
from marsad.models.engines import Notification
from marsad.rbac.service import get_setting

STATUSES = {"submitted": "مُقدَّم", "waiting": "قيد الانتظار", "partial": "رُدّ جزئيًا", "answered": "رُدّ",
            "refused": "رُفض", "late": "متأخر"}
OPEN = ("submitted", "waiting", "late")  # ما زال ينتظر ردًا
SETTINGS_KEY = "foi.settings"
DEFAULTS = {"deadline_days": 30, "remind_days": 5}


class FoiError(ValueError):
    pass


def settings(db: Session) -> dict:
    return {**DEFAULTS, **(get_setting(db, SETTINGS_KEY, {}) or {})}


def aware(d: datetime | None) -> datetime | None:
    if d is None:
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def due_from(submitted: datetime, days: int) -> datetime:
    return aware(submitted) + timedelta(days=days)


def check_days(days) -> int:
    try:
        n = int(days)
    except (TypeError, ValueError):
        raise FoiError("المهلة عدد أيام من 1 إلى 365.") from None
    if not 1 <= n <= 365:
        raise FoiError("المهلة عدد أيام من 1 إلى 365.")
    return n


def visible_clause(user: User):
    return or_(InfoRequest.owner_id == user.id, InfoRequest.shared.is_(True))


def can_view(user: User, r: InfoRequest) -> bool:
    return r.owner_id == user.id or r.shared


def can_edit(user: User, r: InfoRequest) -> bool:
    """تحديث الحالة والرد والمرفقات: صاحب الطلب، أو زميل إن كان الطلب مشتركًا."""
    return r.owner_id == user.id or r.shared


def is_owner(user: User, r: InfoRequest) -> bool:
    """بيانات الطلب نفسها (الجهة والموضوع والتواريخ والمهلة والمشاركة والقضية والحذف): لصاحبه وحده."""
    return r.owner_id is not None and r.owner_id == user.id


def is_overdue(r: InfoRequest, now: datetime | None = None) -> bool:
    return r.status in OPEN and aware(r.due_at) <= (now or utcnow())


def days_left(r: InfoRequest, now: datetime | None = None) -> int:
    """الأيام الباقية بالتقويم (بتوقيت عمّان) كما يعدّها الصحفي: مهلة 30 يومًا قُدّمت اليوم «بقي 30 يومًا» لا 29.
    سالب: فات الموعد (يوم واحد على الأقل)."""
    from zoneinfo import ZoneInfo

    tz = ZoneInfo("Asia/Amman")
    n = (aware(r.due_at).astimezone(tz).date() - (now or utcnow()).astimezone(tz).date()).days
    return n if n >= 0 else min(-1, n)


def log(r: InfoRequest, user: User | None, what: str) -> None:
    r.history = [*(r.history or []), {"at": utcnow().isoformat(), "by": getattr(user, "id", None), "what": what}][-200:]


def view(r: InfoRequest, names: dict[int, str] | None = None, now: datetime | None = None, viewer_id: int | None = None) -> dict:
    now = now or utcnow()
    names = names or {}
    status = "late" if is_overdue(r, now) else r.status
    return {"id": r.id, "authority": r.authority, "subject": r.subject, "details": r.details, "reference": r.reference,
            "submitted_at": aware(r.submitted_at).isoformat(), "deadline_days": r.deadline_days, "due_at": aware(r.due_at).isoformat(),
            "status": status, "status_ar": STATUSES.get(status, status), "overdue": is_overdue(r, now),
            "days_left": days_left(r, now) if r.status in OPEN else None,
            "reply_text": r.reply_text, "replied_at": r.replied_at.isoformat() if r.replied_at else None,
            "attachments": [{"index": i, "name": a.get("name", ""), "size": a.get("size", 0), "sha256": a.get("sha256", ""),
                             "added_at": a.get("added_at")} for i, a in enumerate(r.attachments or [])],
            "case_id": r.case_id, "shared": r.shared, "owner_id": r.owner_id, "owner": names.get(r.owner_id or 0, ""),
            "mine": viewer_id is not None and r.owner_id == viewer_id,
            "history": [{**h, "by_name": names.get(h.get("by") or 0, "")} for h in (r.history or [])][-50:],
            "created_at": r.created_at.isoformat()}


def reminders(db: Session, now: datetime | None = None) -> dict:
    """المهمة اليومية: تذكير قبل انتهاء المهلة، وتنبيه عند التأخر (مرة واحدة لكل منهما)، وتحويل الحالة إلى «متأخر»."""
    now = now or utcnow()
    days = int(settings(db).get("remind_days") or 5)
    soon = late = 0
    for r in db.scalars(select(InfoRequest).where(InfoRequest.status.in_(OPEN))).all():
        due = aware(r.due_at)
        if due <= now:
            if r.status != "late":
                r.status = "late"
                log(r, None, "فات موعد الرد دون جواب: صار الطلب «متأخر»")
            if r.reminded_late_at is None:
                late += 1
                r.reminded_late_at = now
                if r.owner_id:
                    db.add(Notification(kind="foi.late", user_id=r.owner_id,
                                        text=f"⏰ تأخرت «{r.authority}» في الرد على طلب المعلومات «{r.subject[:120]}». "
                                             f"فات الموعد ({days_ar(-days_left(r, now))}).\n/foi?id={r.id}"))
        elif due - now <= timedelta(days=days) and r.reminded_before_at is None:
            soon += 1
            r.reminded_before_at = now
            if r.owner_id:
                left = max(0, days_left(r, now))
                db.add(Notification(kind="foi.due", user_id=r.owner_id,
                                    text=f"تقترب مهلة الرد على طلب المعلومات «{r.subject[:120]}» لدى «{r.authority}»: "
                                         f"{'تنتهي اليوم' if left == 0 else 'بقي ' + days_ar(left)}.\n/foi?id={r.id}"))
    return {"soon": soon, "late": late}


def days_ar(n: int) -> str:
    from marsad.core.arabic import count_ar

    return count_ar(max(0, n), "day")
