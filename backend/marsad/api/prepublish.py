"""قائمة «قبل النشر» على الشائعة (قبل اعتماد الحكم) وعلى مسودة القصة (قبل التصدير)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from marsad.api.deps import current_user
from marsad.audit import record
from marsad.db import get_db
from marsad.desk import prepublish as svc
from marsad.models import User
from marsad.rbac.service import effective_permissions, set_setting

router = APIRouter(prefix="/api/prepublish", tags=["prepublish"])
CLAIM_PERMS = {"claims.create", "verdicts.propose", "verdicts.approve"}
DRAFT_PERMS = {"stories.write", "stories.approve"}


def _target(db: Session, user: User, kind: str, tid: int) -> dict:
    perms = effective_permissions(user)
    if kind == "claim":
        if not CLAIM_PERMS & perms:
            raise HTTPException(403, "لا تملك صلاحية لهذه الصفحة. اطلبها من المدير.")
    elif kind == "draft":
        if not DRAFT_PERMS & perms:
            raise HTTPException(403, "لا تملك صلاحية لهذه الصفحة. اطلبها من المدير.")
        from marsad.api.cases import _draft

        _draft(db, tid, user)  # عضوية التحقيق (404/403 برسالته)
    else:
        raise HTTPException(404, "غير موجود")
    m = svc.material(db, kind, tid)
    if m is None:
        raise HTTPException(404, "غير موجود")
    return m


def settings_editor(user: User = Depends(current_user)) -> User:
    """بنود القائمة يعدّلها المحرّر (من يعتمد الأحكام أو القصص) أو مدير المستخدمين."""
    if not ({"users.manage", "verdicts.approve", "stories.approve"} & effective_permissions(user)):
        raise HTTPException(403, "تعديل بنود قائمة «قبل النشر» للمحرّرين ومدير البرنامج.")
    return user


def _may_override(db: Session, user: User, kind: str, tid: int) -> None:
    """تجاوز القائمة بسبب: لصاحب الشائعة أو المُسند إليه أو المحرّر (من يعتمد)، ولصاحب المسودة أو معتمد القصص.
    الزميل الآخر يستطيع تعليم البنود، ولا يتجاوز القائمة على عمل غيره."""
    perms = effective_permissions(user)
    if kind == "claim":
        from marsad.models.claims import Claim

        c = db.get(Claim, tid)
        if "verdicts.approve" in perms or (c is not None and user.id in (c.created_by, c.assignee_id)):
            return
        raise HTTPException(403, "تجاوز القائمة لصاحب الشائعة أو المُسند إليه أو المحرّر. علّم البنود التي راجعتها، أو اطلب من المحرّر.")
    from marsad.models.cases import Draft

    d = db.get(Draft, tid)
    if "stories.approve" in perms or (d is not None and d.author_id == user.id):
        return
    raise HTTPException(403, "تجاوز القائمة لكاتب المسودة أو معتمد القصص.")


def _out(db: Session, user: User, kind: str, tid: int, m: dict) -> dict:
    """حالة القائمة ومعها ما يحق لهذا المستخدم: التجاوز وتعديل البنود (تُخفي الواجهة ما لا يحق له)."""
    v = svc.view(db, kind, tid, m)
    try:
        _may_override(db, user, kind, tid)
        v["can_override"] = True
    except HTTPException:
        v["can_override"] = False
    v["can_edit_items"] = bool({"users.manage", "verdicts.approve", "stories.approve"} & effective_permissions(user))
    return v


@router.get("/settings")
def get_settings(_: User = Depends(current_user), db: Session = Depends(get_db)):
    return svc.settings(db)


class Item(BaseModel):
    key: str = ""
    label: str = ""
    hint: str = ""


class SettingsIn(BaseModel):
    items: list[Item]
    mode: str = "confirm"


@router.put("/settings")
def put_settings(body: SettingsIn, user: User = Depends(settings_editor), db: Session = Depends(get_db)):
    try:
        v = svc.clean_settings([i.model_dump() for i in body.items], body.mode)
    except svc.CheckError as e:
        raise HTTPException(422, str(e)) from None
    set_setting(db, svc.SETTINGS_KEY, v, user)
    record(db, user, "prepublish.settings", "setting", svc.SETTINGS_KEY, None, {"items": len(v["items"]), "mode": v["mode"]})
    db.commit()
    return svc.settings(db)


@router.post("/settings/reset")
def reset_settings(user: User = Depends(settings_editor), db: Session = Depends(get_db)):
    set_setting(db, svc.SETTINGS_KEY, {"items": svc.DEFAULT_ITEMS, "mode": "confirm"}, user)
    record(db, user, "prepublish.settings", "setting", svc.SETTINGS_KEY, None, {"reset": True})
    db.commit()
    return svc.settings(db)


BUSY = "زميل يعدّل هذه القائمة الآن. أعد المحاولة بعد لحظة."


def _save(db: Session, fn) -> None:
    """تعديل القائمة ثم الحفظ؛ تعارض متزامن نادر يُعاد مرة واحدة، ثم رسالة واضحة بدل خطأ داخلي."""
    for attempt in (1, 2):
        try:
            fn()
            db.commit()
            return
        except (IntegrityError, OperationalError):
            db.rollback()
            if attempt == 2:
                raise HTTPException(409, BUSY) from None


@router.get("/{kind}/{tid}")
def get_check(kind: str, tid: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    m = _target(db, user, kind, tid)
    return _out(db, user, kind, tid, m)


class TickIn(BaseModel):
    key: str
    done: bool = True


@router.post("/{kind}/{tid}/tick")
def tick(kind: str, tid: int, body: TickIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    m = _target(db, user, kind, tid)

    def go():
        try:
            svc.tick(db, user, kind, tid, body.key, body.done)
        except svc.CheckError as e:
            raise HTTPException(422, str(e)) from None

    _save(db, go)
    return _out(db, user, kind, tid, m)


@router.post("/{kind}/{tid}/complete")
def complete(kind: str, tid: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    m = _target(db, user, kind, tid)

    def go():
        try:
            svc.complete(db, user, kind, tid, m)
        except svc.CheckError as e:
            raise HTTPException(422, str(e)) from None
        record(db, user, "prepublish.complete", kind, tid)

    _save(db, go)
    return _out(db, user, kind, tid, m)


@router.post("/{kind}/{tid}/review-all")
def review_all(kind: str, tid: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """«راجعتُها كلها»: ضغطة واحدة تعلّم البنود التي تنطبق وتُكمل القائمة، باسم من ضغطها وفي السجل."""
    m = _target(db, user, kind, tid)

    def go():
        try:
            svc.review_all(db, user, kind, tid, m)
        except svc.CheckError as e:
            raise HTTPException(422, str(e)) from None
        record(db, user, "prepublish.review_all", kind, tid)

    _save(db, go)
    return _out(db, user, kind, tid, m)


class OverrideIn(BaseModel):
    reason: str = ""


@router.post("/{kind}/{tid}/override")
def override(kind: str, tid: int, body: OverrideIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    m = _target(db, user, kind, tid)
    _may_override(db, user, kind, tid)
    from marsad.text import clean_input

    reason = clean_input(body.reason, multiline=True)

    def go():
        try:
            svc.override(db, user, kind, tid, reason, m)
        except svc.CheckError as e:
            raise HTTPException(422, str(e)) from None
        record(db, user, "prepublish.override", kind, tid, None, {"reason": reason[:500]})

    _save(db, go)
    return _out(db, user, kind, tid, m)
