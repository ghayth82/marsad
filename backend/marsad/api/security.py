"""«الأمان» في الإدارة: الموافقة الثانية على العمليات الحساسة، وموجز «من رأى ماذا»، وسلامة سجل العمليات،
و«القفل السريع» (وضع السفر) لكل مستخدم."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from marsad.api.deps import current_user, require
from marsad.db import get_db
from marsad.models import User
from marsad.org import sensitive

router = APIRouter(prefix="/api", tags=["security"])


def watcher(user: User = Depends(current_user)) -> User:
    if not sensitive.can_decide(user):
        raise HTTPException(403, "هذه الصفحة للمدراء والمحرّرين")
    return user


@router.get("/admin/security")
def overview(user: User = Depends(watcher), db: Session = Depends(get_db)):
    from marsad import audit

    return {"second_approver": sensitive.settings(db), "actions": sensitive.SECOND,
            "pending": [sensitive.view(db, r) for r in sensitive.pending(db)],
            "recent": [sensitive.view(db, r) for r in sensitive.recent(db)],
            "digest": sensitive.digest(db, 7), "audit_head": audit.head(db), "me": user.id}


class SecondIn(BaseModel):
    value: dict[str, bool]


@router.put("/admin/security/second-approver")
def put_second(body: SecondIn, user: User = Depends(require("system.manage")), db: Session = Depends(get_db)):
    try:
        v = sensitive.set_settings(db, user, body.value)
    except sensitive.NeedsApproval as e:
        db.commit()
        return sensitive.accepted(e)
    db.commit()
    return {"second_approver": v}


class DecideIn(BaseModel):
    approve: bool
    note: str = Field("", max_length=300)


@router.post("/admin/security/approvals/{rid}")
def decide(rid: int, body: DecideIn, user: User = Depends(watcher), db: Session = Depends(get_db)):
    try:
        r = sensitive.decide(db, user, rid, body.approve, body.note)
    except sensitive.ApprovalError as e:
        raise HTTPException(422, str(e)) from None
    db.commit()
    return sensitive.view(db, r)


@router.post("/admin/security/audit-verify")
def audit_verify(_: User = Depends(require("system.manage")), db: Session = Depends(get_db)):
    """«تحقق من سلامة السجل»: يختم ما ينتظر ثم يعيد حساب السلسلة كلها."""
    from marsad import audit

    audit.seal(db)
    db.commit()
    return audit.verify(db)


# ---------- القفل السريع ----------

class LockIn(BaseModel):
    hide: bool = True


@router.post("/me/quick-lock")
def quick_lock(body: LockIn, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """«القفل السريع» (عند الحدود أو تحت الضغط): يقفل دفتر مصادري، ويخرجني من كل الأجهزة،
    ويخفي تحقيقاتي والشائعات السرية حتى أدخل برمز الاسترداد."""
    from marsad.auth import travel

    out = travel.lock(db, user, hide=body.hide, ip=request.client.host if request.client else "")
    db.commit()
    return out


@router.post("/me/quick-lock/prepare")
def quick_lock_prepare(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """«جهّز رمز الرجوع» قبل السفر: يظهر مرة واحدة، ويُبطل السابق."""
    from marsad.auth import travel

    code = travel.prepare(db, user)
    db.commit()
    return {**travel.state(db, user), "code": code}


@router.get("/me/quick-lock")
def quick_lock_state(user: User = Depends(current_user), db: Session = Depends(get_db)):
    from marsad.auth import travel

    return travel.state(db, user)


class UnlockIn(BaseModel):
    code: str = Field(..., min_length=6, max_length=200)


@router.post("/me/quick-lock/release")
def quick_unlock(body: UnlockIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    from marsad.auth import travel

    try:
        out = travel.release(db, user, body.code)
    except travel.TravelError as e:
        db.commit()
        raise HTTPException(422, str(e)) from None
    db.commit()
    return out
