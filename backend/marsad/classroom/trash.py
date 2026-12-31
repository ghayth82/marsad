"""المحذوفات: الصفوف والواجبات والتمارين والدروس المكتوبة تُحذف حذفًا مؤقتًا، وتبقى 30 يومًا ثم تُحذف نهائيًا.

- كل استعلام ORM يُخفي المحذوف تلقائيًا (do_orm_execute + with_loader_criteria). من يحتاجه (المحذوفات نفسها)
  يمرّر execution_options(include_deleted=True).
- حذف الصف يحذف واجباته معه بالختم نفسه، واسترجاعه يعيدها معه.
- التمرين الموجود في واجب قائم أو في تحدٍّ لا يُحذف: يُطلب حذفه من الواجب أولًا.
"""

from __future__ import annotations

from datetime import timedelta

from sqlalchemy import event, select
from sqlalchemy.orm import Session, with_loader_criteria

from marsad.db import utcnow
from marsad.models.classroom import Assignment, CustomLesson, TrainingClass, WeeklyChallenge
from marsad.models.reports import Exercise
from marsad.models import User

KEEP = timedelta(days=30)
SOFT = (TrainingClass, Assignment, Exercise, CustomLesson)
KINDS = {"class": TrainingClass, "assignment": Assignment, "exercise": Exercise, "lesson": CustomLesson}
KIND_AR = {"class": "صف", "assignment": "واجب", "exercise": "تمرين", "lesson": "درس"}


class TrashError(ValueError):
    pass


@event.listens_for(Session, "do_orm_execute")
def _hide_deleted(state):
    if not state.is_select or state.execution_options.get("include_deleted"):
        return
    for m in SOFT:
        state.statement = state.statement.options(
            with_loader_criteria(m, lambda cls: cls.deleted_at.is_(None), include_aliases=True))


def _all(db: Session, stmt):
    return db.execute(stmt.execution_options(include_deleted=True)).scalars()


def get_any(db: Session, kind: str, oid: int):
    m = KINDS.get(kind)
    if m is None:
        raise TrashError("نوع غير معروف")
    return db.execute(select(m).where(m.id == oid).execution_options(include_deleted=True)).scalar_one_or_none()


def _title(kind: str, o) -> str:
    if kind == "lesson":
        return (o.data or {}).get("title") or o.key
    return getattr(o, "name", None) or getattr(o, "title", "") or ""


def exercise_in_use(db: Session, ex: Exercise) -> str | None:
    """اسم الواجب (أو «التحدي الأسبوعي») الذي يستعمل التمرين، أو None."""
    for a in db.scalars(select(Assignment)):
        if ex.id in (a.exercise_ids or []):
            return f"الواجب «{a.title}»"
    if db.scalar(select(WeeklyChallenge.id).where(WeeklyChallenge.exercise_id == ex.id).limit(1)):
        return "التحدي الأسبوعي"
    return None


def soft_delete(db: Session, user: User, kind: str, o) -> dict:
    if o.deleted_at is not None:
        raise TrashError("محذوف من قبل")
    if kind == "exercise":
        where = exercise_in_use(db, o)
        if where:
            raise TrashError(f"هذا التمرين مستعمل في {where}. احذفه من هناك أولًا، أو احذف الواجب نفسه.")
    now = utcnow()
    o.deleted_at, o.deleted_by = now, user.id
    n = 0
    if kind == "class":
        for a in db.scalars(select(Assignment).where(Assignment.class_id == o.id)):
            a.deleted_at, a.deleted_by = now, user.id
            n += 1
    db.flush()
    return {"kind": kind, "id": o.id, "title": _title(kind, o), "with_assignments": n,
            "purge_at": (now + KEEP).isoformat()}


def restore(db: Session, kind: str, o) -> dict:
    if o.deleted_at is None:
        raise TrashError("ليس في المحذوفات")
    stamp = o.deleted_at
    if kind == "assignment":
        c = get_any(db, "class", o.class_id)
        if c is not None and c.deleted_at is not None:
            raise TrashError("صف هذا الواجب محذوف. استرجع الصف، فيعود الواجب معه.")
    if kind == "lesson":
        clash = db.scalar(select(CustomLesson.id).where(CustomLesson.key == o.key, CustomLesson.id != o.id))
        if clash:
            raise TrashError("يوجد درس آخر بالمفتاح نفسه.")
    o.deleted_at = o.deleted_by = None
    n = 0
    if kind == "class":
        for a in _all(db, select(Assignment).where(Assignment.class_id == o.id, Assignment.deleted_at == stamp)):
            a.deleted_at = a.deleted_by = None
            n += 1
    db.flush()
    return {"kind": kind, "id": o.id, "title": _title(kind, o), "with_assignments": n}


def purge_due(db: Session) -> int:
    """يحذف نهائيًا ما مضى عليه 30 يومًا في المحذوفات. الواجبات أولًا ثم الصفوف (الحذف يتسلسل إلى الإجابات)."""
    cut = utcnow() - KEEP
    n = 0
    for m in (Assignment, CustomLesson, TrainingClass, Exercise):
        for o in list(_all(db, select(m).where(m.deleted_at.is_not(None), m.deleted_at < cut))):
            db.delete(o)
            n += 1
    if n:
        db.flush()
    return n


def listing(db: Session, user: User, can_see) -> list[dict]:
    """ما في المحذوفات مما يحق للمستخدم استرجاعه (can_see(kind, obj))، الأحدث أولًا."""
    purge_due(db)
    out = []
    for kind, m in KINDS.items():
        for o in _all(db, select(m).where(m.deleted_at.is_not(None))):
            if kind == "assignment":
                c = get_any(db, "class", o.class_id)
                if c is not None and c.deleted_at == o.deleted_at:
                    continue  # يعود مع صفه
            if not can_see(kind, o):
                continue
            by = db.get(User, o.deleted_by) if o.deleted_by else None
            out.append({"kind": kind, "kind_ar": KIND_AR[kind], "id": o.id, "title": _title(kind, o),
                        "deleted_at": o.deleted_at.isoformat(), "purge_at": (o.deleted_at + KEEP).isoformat(),
                        "deleted_by": (by.full_name or by.email) if by else None})
    out.sort(key=lambda r: r["deleted_at"], reverse=True)
    return out
