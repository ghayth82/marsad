"""الملاحظات الداخلية على الشائعة وسجل الاعتراضات (J2، 24 ديسمبر). المنطق في marsad/editorial/core.py."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from marsad.api.deps import current_user
from marsad.db import get_db
from marsad.editorial import core as ed
from marsad.models import User
from marsad.models.claims import Appeal, Claim
from marsad.rbac.service import effective_permissions, set_setting

router = APIRouter(prefix="/api", tags=["editorial"])
WORK = {"claims.create", "verdicts.propose", "verdicts.approve"}


def _worker(user: User = Depends(current_user)) -> User:
    if not (WORK & effective_permissions(user)):
        raise HTTPException(403, "الملاحظات الداخلية والاعتراضات لمن يعمل على الشائعات.")
    return user


def _claim(db: Session, cid: int) -> Claim:
    c = db.get(Claim, cid)
    if c is None:
        raise HTTPException(404, "غير موجود")
    return c


class NoteIn(BaseModel):
    body: str = Field(min_length=1, max_length=5000)
    request_evidence: bool = False


@router.get("/claims/{cid}/notes")
def list_notes(cid: int, _: User = Depends(_worker), db: Session = Depends(get_db)):
    return {"notes": ed.notes(db, _claim(db, cid))}


@router.post("/claims/{cid}/notes")
def add_note(cid: int, body: NoteIn, user: User = Depends(_worker), db: Session = Depends(get_db)):
    c = _claim(db, cid)
    try:
        ed.add_note(db, user, c, body.body, body.request_evidence)
    except ed.EditorialError as e:
        raise HTTPException(422, str(e)) from None
    db.commit()
    return {"notes": ed.notes(db, c)}


class AppealIn(BaseModel):
    complainant: str = Field("", max_length=300)
    contact: str = Field("", max_length=300)
    channel: str = Field("", max_length=40)
    text: str = Field(min_length=1, max_length=5000)
    received_at: str | None = None
    legal: bool = False


def _names(db: Session, ids) -> dict[int, str]:
    ids = {i for i in ids if i}
    return {u.id: (u.full_name or u.email.split("@")[0]) for u in db.scalars(select(User).where(User.id.in_(ids or {-1})))}


def _can_contact(user: User) -> bool:
    return "verdicts.approve" in effective_permissions(user)


@router.get("/claims/{cid}/appeals")
def claim_appeals(cid: int, user: User = Depends(_worker), db: Session = Depends(get_db)):
    c = _claim(db, cid)
    rows = list(db.scalars(select(Appeal).where(Appeal.claim_id == c.id).order_by(Appeal.id.desc())))
    names = _names(db, {a.decided_by for a in rows})
    return {"appeals": [ed.appeal_view(db, a, names, _can_contact(user)) for a in rows], "channels": ed.CHANNELS, "days": ed.appeal_days(db)}


@router.post("/claims/{cid}/appeals")
def add_appeal(cid: int, body: AppealIn, user: User = Depends(_worker), db: Session = Depends(get_db)):
    c = _claim(db, cid)
    try:
        a = ed.add_appeal(db, user, c, body.model_dump())
    except ed.EditorialError as e:
        raise HTTPException(422, str(e)) from None
    db.commit()
    return ed.appeal_view(db, a, {}, _can_contact(user))


class DecideIn(BaseModel):
    outcome: str
    note: str = ""


@router.put("/appeals/{aid}")
def decide(aid: int, body: DecideIn, user: User = Depends(_worker), db: Session = Depends(get_db)):
    a = db.get(Appeal, aid)
    if a is None:
        raise HTTPException(404, "غير موجود")
    try:
        ed.decide(db, user, a, body.outcome, body.note)
    except ed.EditorialError as e:
        raise HTTPException(422, str(e)) from None
    db.commit()
    out = ed.appeal_view(db, a, _names(db, {a.decided_by}), _can_contact(user))
    if a.status == "upheld":
        out["message"] = "قُبل الاعتراض. افتح البطاقة واضغط «صحّح الحكم»، واكتب السبب؛ يظهر التصحيح علنًا في سجل التصحيحات."
    return out


@router.get("/appeals")
def all_appeals(status: str = "", user: User = Depends(_worker), db: Session = Depends(get_db)):
    q = select(Appeal).order_by(Appeal.status != "open", Appeal.due_at, Appeal.id.desc())
    if status:
        q = q.where(Appeal.status == status)
    rows = list(db.scalars(q.limit(500)))
    names = _names(db, {a.decided_by for a in rows})
    return {"appeals": [ed.appeal_view(db, a, names, _can_contact(user)) for a in rows], "summary": ed.summary(db),
            "channels": ed.CHANNELS}


class DaysIn(BaseModel):
    days: int = Field(ge=1, le=90)


@router.put("/appeals-settings")
def put_days(body: DaysIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """مدة الرد المعلنة على الاعتراض (بالأيام)، يحددها المدير كما في صفحة الشفافية."""
    if not ({"users.manage", "system.manage"} & effective_permissions(user)):
        raise HTTPException(403, "مدة الرد على الاعتراضات يحددها المدير.")
    from marsad.audit import record

    set_setting(db, ed.APPEAL_DAYS_KEY, body.days, user)
    record(db, user, "appeal.days", "setting", ed.APPEAL_DAYS_KEY, None, {"days": body.days})
    db.commit()
    return {"days": ed.appeal_days(db)}
