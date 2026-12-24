"""الإعداد الأول للمدير، و«جاهزية غرفة الأخبار»، ونمط الواجهة الافتراضي."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from marsad import onboarding as ob
from marsad.api.deps import current_user
from marsad.db import get_db
from marsad.models import User
from marsad.rbac.service import effective_permissions, set_setting

router = APIRouter(prefix="/api", tags=["onboarding"])
ADMIN = {"users.manage", "system.manage"}


def admin(user: User = Depends(current_user)) -> User:
    if not ADMIN & effective_permissions(user):
        raise HTTPException(403, "لا تملك صلاحية لهذه الصفحة. اطلبها من المدير.")
    return user


@router.get("/onboarding/readiness")
def readiness(_: User = Depends(admin), db: Session = Depends(get_db)):
    return ob.readiness(db)


class NewsroomIn(BaseModel):
    name: str = Field("", max_length=200)
    url: str = Field("", max_length=500)


@router.post("/onboarding/newsroom")
def newsroom(body: NewsroomIn, user: User = Depends(admin), db: Session = Depends(get_db)):
    try:
        out = ob.set_newsroom(db, user, body.name, body.url)
    except ValueError as e:
        raise HTTPException(422, str(e)) from None
    db.commit()
    return out


class AckIn(BaseModel):
    key: str = Field(max_length=40)
    value: bool = True


@router.post("/onboarding/ack")
def ack(body: AckIn, user: User = Depends(admin), db: Session = Depends(get_db)):
    try:
        st = ob.ack(db, user, body.key, body.value)
    except ValueError as e:
        raise HTTPException(422, str(e)) from None
    db.commit()
    return {"state": st}


class PatternIn(BaseModel):
    pattern: Literal["a", "b", "c"]


@router.get("/ui-default")
def get_default(_: User = Depends(current_user), db: Session = Depends(get_db)):
    return {"pattern": ob.default_pattern(db), "patterns": ob.PATTERNS}


@router.put("/admin/ui-default")
def put_default(body: PatternIn, user: User = Depends(admin), db: Session = Depends(get_db)):
    """النمط الذي يبدأ به كل مستخدم لم يختر نمطه بنفسه. من اختار نمطًا يبقى على اختياره."""
    from marsad.audit import record

    before = ob.default_pattern(db)
    set_setting(db, ob.PATTERN_KEY, body.pattern)
    record(db, user, "ui.default_pattern", "setting", ob.PATTERN_KEY, {"pattern": before}, {"pattern": body.pattern})
    db.commit()
    return {"pattern": body.pattern}
