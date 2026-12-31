"""محرّر الدروس والمحذوفات في التدريب.

- المدير: يعدّل الدروس الأصلية ويخفيها ويرجعها إلى نسختها الأولى، ويضيف دروسًا تظهر للجميع.
- المدرّس: يضيف دروسًا لا يراها إلا طلاب صفوفه، ويعدّلها ويحذفها.
- الحذف (صف، واجب، تمرين، درس مكتوب) إلى «المحذوفات» 30 يومًا، ثم نهائيًا. الدرس الأصلي يُخفى ولا يُحذف.
- درجات الطلاب (lesson_progress) لا تُمسّ بأي من ذلك.
"""

from __future__ import annotations

import secrets

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from marsad.api.deps import current_user
from marsad.audit import record
from marsad.classroom import core, lessons, trash
from marsad.db import get_db, utcnow
from marsad.models import User
from marsad.models.classroom import CustomLesson, TrainingClass
from marsad.rbac.service import effective_permissions

router = APIRouter(prefix="/api", tags=["classroom"])


def author(user: User = Depends(current_user)) -> User:
    if not (core.is_admin(user) or core.can_teach(user)):
        raise HTTPException(403, "محرّر الدروس للمدير والمدرّسين. اطلب الصلاحية من المدير.")
    return user


def _taught(db: Session, user: User) -> list[TrainingClass]:
    q = select(TrainingClass).where(TrainingClass.archived.is_(False))
    if not core.is_admin(user):
        q = q.where(TrainingClass.teacher_id == user.id)
    return list(db.scalars(q.order_by(TrainingClass.name)))


def _row(db: Session, key: str) -> CustomLesson | None:
    return db.scalar(select(CustomLesson).where((CustomLesson.key == key) | (CustomLesson.builtin_key == key)))


def _can_edit(user: User, r: CustomLesson | None, builtin: bool) -> bool:
    if core.is_admin(user):
        return True
    return not builtin and r is not None and r.owner_id == user.id


def _fail(e: Exception):
    raise HTTPException(422, str(e)) from None


def _summary(d: dict) -> dict:
    return {"title": d.get("title", ""), "minutes": d.get("minutes"), "summary": d.get("summary", ""),
            "questions": len(d.get("practice") or [])}


@router.get("/classroom/lesson-editor")
def editor_list(user: User = Depends(author), db: Session = Depends(get_db)):
    admin = core.is_admin(user)
    rows = list(db.scalars(select(CustomLesson)))
    over = {r.builtin_key: r for r in rows if r.builtin_key}
    classes = {c.id: c.name for c in _taught(db, user)}
    out = []
    for d in lessons.all_lessons():
        r = over.get(d["key"])
        cur = lessons._from_row(r, d) if r is not None and r.data else d
        out.append({"key": d["key"], "kind": "builtin", **_summary(cur), "edited": bool(r and r.data),
                    "hidden": bool(r and r.hidden), "can_edit": admin, "scope": "all", "classes": []})
    for r in rows:
        if r.builtin_key or not (admin or r.owner_id == user.id):
            continue
        owner = db.get(User, r.owner_id) if r.owner_id else None
        out.append({"key": r.key, "kind": "custom", **_summary(r.data or {}), "edited": False, "hidden": r.hidden,
                    "can_edit": True, "scope": r.scope, "classes": [classes.get(i, f"صف {i}") for i in (r.class_ids or [])],
                    "owner": (owner.full_name or owner.email) if owner else None})
    return {"lessons": out, "is_admin": admin, "classes": [{"id": i, "name": n} for i, n in classes.items()],
            "min_questions": lessons.MIN_QUESTIONS}


@router.get("/classroom/lesson-editor/{key}")
def editor_get(key: str, user: User = Depends(author), db: Session = Depends(get_db)):
    """الدرس كاملًا بأجوبته للتحرير."""
    base = lessons.get(key)
    r = _row(db, key)
    if base is None and r is None:
        raise HTTPException(404, "الدرس غير موجود")
    if not _can_edit(user, r, base is not None):
        raise HTTPException(403, "لا تستطيع تعديل هذا الدرس.")
    d = lessons._from_row(r, base) if r is not None and r.data else dict(base)
    data = {k: d.get(k) for k in lessons.EDITABLE}
    return {"key": key, "kind": "builtin" if base else "custom", "data": data, "hidden": bool(r and r.hidden),
            "edited": bool(base and r and r.data), "scope": r.scope if r and not base else "all",
            "class_ids": (r.class_ids or []) if r and not base else []}


class LessonIn(BaseModel):
    data: dict
    scope: str = Field("class", pattern="^(all|class)$")
    class_ids: list[int] = Field(default_factory=list, max_length=200)


def _scope(db: Session, user: User, body: LessonIn) -> tuple[str, list[int]]:
    if core.is_admin(user) and body.scope == "all":
        return "all", []
    allowed = {c.id for c in _taught(db, user)}
    ids = sorted({i for i in body.class_ids if i in allowed})
    if not ids:
        raise HTTPException(422, "اختر صفًا واحدًا على الأقل من صفوفك ليظهر الدرس لطلابه.")
    return "class", ids


@router.post("/classroom/lesson-editor")
def editor_create(body: LessonIn, user: User = Depends(author), db: Session = Depends(get_db)):
    key = "c-" + secrets.token_hex(4)
    try:
        data = lessons.clean(body.data, key)
    except lessons.LessonError as e:
        _fail(e)
    scope, ids = _scope(db, user, body)
    data.pop("key", None)
    r = CustomLesson(key=key, scope=scope, class_ids=ids, data=data, owner_id=user.id)
    db.add(r)
    db.flush()
    record(db, user, "lesson.create", "lesson", key, None, {"title": data["title"], "scope": scope})
    db.commit()
    return {"key": key, "title": data["title"]}


@router.put("/classroom/lesson-editor/{key}")
def editor_save(key: str, body: LessonIn, user: User = Depends(author), db: Session = Depends(get_db)):
    base = lessons.get(key)
    r = _row(db, key)
    if base is None and r is None:
        raise HTTPException(404, "الدرس غير موجود")
    if not _can_edit(user, r, base is not None):
        raise HTTPException(403, "لا تستطيع تعديل هذا الدرس.")
    try:
        data = lessons.clean(body.data, key)
    except lessons.LessonError as e:
        _fail(e)
    data.pop("key", None)
    before = (r.data or {}).get("title") if r else (base or {}).get("title")
    if base is not None:  # تعديل درس أصلي: صف بمفتاحه، والأصل في ملفه لا يتغير
        if r is None:
            r = CustomLesson(key=f"b-{key}", builtin_key=key, scope="all", class_ids=[], data={}, owner_id=user.id)
            db.add(r)
        r.data = data
    else:
        r.scope, r.class_ids = _scope(db, user, body)
        r.data = data
    r.updated_at = utcnow()
    record(db, user, "lesson.edit", "lesson", key, {"title": before}, {"title": data["title"]})
    db.commit()
    return {"key": key, "title": data["title"], "edited": True}


class HideIn(BaseModel):
    hidden: bool


@router.post("/classroom/lesson-editor/{key}/hide")
def editor_hide(key: str, body: HideIn, user: User = Depends(author), db: Session = Depends(get_db)):
    """إخفاء الدرس عن الطلاب دون حذفه (الدرس الأصلي لا يُحذف، يُخفى فقط). درجاتهم فيه تبقى."""
    base = lessons.get(key)
    r = _row(db, key)
    if base is None and r is None:
        raise HTTPException(404, "الدرس غير موجود")
    if not _can_edit(user, r, base is not None):
        raise HTTPException(403, "لا تستطيع تغيير هذا الدرس.")
    if r is None:
        r = CustomLesson(key=f"b-{key}", builtin_key=key, scope="all", class_ids=[], data={}, owner_id=user.id)
        db.add(r)
    r.hidden = body.hidden
    r.updated_at = utcnow()
    record(db, user, "lesson.hide" if body.hidden else "lesson.show", "lesson", key)
    db.commit()
    return {"key": key, "hidden": r.hidden}


@router.post("/classroom/lesson-editor/{key}/reset")
def editor_reset(key: str, user: User = Depends(author), db: Session = Depends(get_db)):
    """«أرجع إلى النسخة الأصلية»: يزيل تعديل المدير ويظهر الدرس كما في ملفه."""
    if lessons.get(key) is None:
        raise HTTPException(422, "هذا ليس درسًا أصليًا.")
    if not core.is_admin(user):
        raise HTTPException(403, "إرجاع الدروس الأصلية للمدير.")
    r = _row(db, key)
    if r is not None:
        db.delete(r)
    record(db, user, "lesson.reset", "lesson", key)
    db.commit()
    return {"key": key, "edited": False, "hidden": False}


@router.delete("/classroom/lesson-editor/{key}")
def editor_delete(key: str, user: User = Depends(author), db: Session = Depends(get_db)):
    if lessons.get(key) is not None:
        raise HTTPException(422, "الدروس الأصلية لا تُحذف. تستطيع إخفاءها عن الطلاب، أو إرجاعها إلى نسختها الأولى.")
    r = _row(db, key)
    if r is None:
        raise HTTPException(404, "الدرس غير موجود")
    if not _can_edit(user, r, False):
        raise HTTPException(403, "لا تستطيع حذف هذا الدرس.")
    out = trash.soft_delete(db, user, "lesson", r)
    record(db, user, "lesson.delete", "lesson", key, {"title": out["title"]})
    db.commit()
    return out


# ---------- حذف الصفوف والواجبات والتمارين، والمحذوفات ----------

def _can_trash(db: Session, user: User, kind: str, o) -> bool:
    if core.is_admin(user):
        return True
    if kind == "class":
        return core.teaches(user, o)
    if kind == "assignment":
        c = trash.get_any(db, "class", o.class_id)
        return c is not None and core.teaches(user, c)
    if kind == "exercise":
        return "training.manage" in effective_permissions(user) and (o.created_by in (None, user.id))
    if kind == "lesson":
        return o.owner_id == user.id
    return False


def _delete(db: Session, user: User, kind: str, oid: int) -> dict:
    o = trash.get_any(db, kind, oid)
    if o is None or o.deleted_at is not None:
        raise HTTPException(404, f"{trash.KIND_AR[kind]} غير موجود")
    if not _can_trash(db, user, kind, o):
        raise HTTPException(403, f"لا تستطيع حذف هذا ال{trash.KIND_AR[kind]}.")
    try:
        out = trash.soft_delete(db, user, kind, o)
    except trash.TrashError as e:
        _fail(e)
    record(db, user, f"{kind}.delete", kind, str(oid), {"title": out["title"]})
    db.commit()
    return out


@router.delete("/classroom/classes/{cid}")
def delete_class(cid: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """حذف الصف مع واجباته إلى «المحذوفات» 30 يومًا. الطلاب لا يرونه بعدها، ودرجاتهم تعود إن استُرجع."""
    return _delete(db, user, "class", cid)


@router.delete("/classroom/assignments/{aid}")
def delete_assignment(aid: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return _delete(db, user, "assignment", aid)


@router.delete("/classroom/exercises/{eid}")
def delete_exercise(eid: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return _delete(db, user, "exercise", eid)


@router.get("/classroom/trash")
def trash_list(user: User = Depends(current_user), db: Session = Depends(get_db)):
    items = trash.listing(db, user, lambda k, o: _can_trash(db, user, k, o))
    db.commit()  # ما انتهت مدته حُذف نهائيًا
    return {"items": items, "keep_days": trash.KEEP.days}


@router.post("/classroom/trash/{kind}/{oid}/restore")
def trash_restore(kind: str, oid: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if kind not in trash.KINDS:
        raise HTTPException(404, "نوع غير معروف")
    o = trash.get_any(db, kind, oid)
    if o is None:
        raise HTTPException(404, "لم يعد في المحذوفات")
    if not _can_trash(db, user, kind, o):
        raise HTTPException(403, "لا تستطيع استرجاع هذا العنصر.")
    try:
        out = trash.restore(db, kind, o)
    except trash.TrashError as e:
        _fail(e)
    record(db, user, f"{kind}.restore", kind, str(oid), None, {"title": out["title"]})
    db.commit()
    return out

