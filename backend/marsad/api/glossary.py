"""«قاموس المصطلحات» في «الإدارة»: المحرر يقترح، ومن يعتمد الأحكام أو المدير يعتمد. يُرسل المعتمد مع الترجمة والعربيزي."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from marsad.api.deps import current_user
from marsad.db import get_db
from marsad.desk import glossary as svc
from marsad.models import User
from marsad.models.glossary import GlossaryTerm
from marsad.rbac.service import effective_permissions

router = APIRouter(prefix="/api/glossary", tags=["glossary"])


def _perms(user: User) -> set[str]:
    return set(effective_permissions(user))


def _viewer(user: User = Depends(current_user)) -> User:
    if not svc.PROPOSE & _perms(user):
        raise HTTPException(403, "قاموس المصطلحات لمن يعمل على الشائعات أو الترجمة. اطلب الصلاحية من المدير.")
    return user


def _term(db: Session, tid: int) -> GlossaryTerm:
    g = db.get(GlossaryTerm, tid)
    if g is None:
        raise HTTPException(404, "المدخل غير موجود")
    return g


def _fail(e: Exception, code: int = 422):
    raise HTTPException(code, str(e)) from None


@router.get("")
def listing(user: User = Depends(_viewer), db: Session = Depends(get_db)):
    return {**svc.listing(db), "can_approve": svc.can_approve(_perms(user)),
            "can_manage": "system.manage" in _perms(user)}


class TermIn(BaseModel):
    kind: str
    source_lang: str = "*"
    target_lang: str = "*"
    source_term: str = Field("", max_length=300)
    target_term: str = Field("", max_length=300)
    note: str = Field("", max_length=500)


@router.post("")
def propose(body: TermIn, user: User = Depends(_viewer), db: Session = Depends(get_db)):
    """المعتمِد يضيف مدخلًا معتمدًا مباشرة؛ غيره يضيف اقتراحًا ينتظر الاعتماد."""
    try:
        g = svc.propose(db, user, _perms(user), approve=True, **body.model_dump())
    except svc.GlossaryError as e:
        _fail(e)
    db.commit()
    return svc.row(g)


@router.put("/{tid}")
def update(tid: int, body: TermIn, user: User = Depends(_viewer), db: Session = Depends(get_db)):
    try:
        g = svc.update(db, user, _perms(user), _term(db, tid), **body.model_dump())
    except svc.GlossaryError as e:
        _fail(e, 403 if "يحتاج" in str(e) else 422)
    db.commit()
    return svc.row(g)


@router.post("/{tid}/approve")
def approve(tid: int, user: User = Depends(_viewer), db: Session = Depends(get_db)):
    try:
        g = svc.decide(db, user, _perms(user), _term(db, tid), True)
    except svc.GlossaryError as e:
        _fail(e, 403)
    db.commit()
    return svc.row(g)


@router.post("/{tid}/reject")
def reject(tid: int, user: User = Depends(_viewer), db: Session = Depends(get_db)):
    try:
        g = svc.decide(db, user, _perms(user), _term(db, tid), False)
    except svc.GlossaryError as e:
        _fail(e, 403)
    db.commit()
    return svc.row(g)


@router.delete("/{tid}")
def delete(tid: int, user: User = Depends(_viewer), db: Session = Depends(get_db)):
    try:
        svc.remove(db, user, _perms(user), _term(db, tid))
    except svc.GlossaryError as e:
        _fail(e, 403)
    db.commit()
    return {"ok": True}


class BuiltinIn(BaseModel):
    enabled: bool


@router.put("/builtin/{bid}")
def builtin(bid: str, body: BuiltinIn, user: User = Depends(_viewer), db: Session = Depends(get_db)):
    if not svc.can_approve(_perms(user)):
        raise HTTPException(403, "إيقاف القواعد المضمّنة لمن يعتمد الأحكام أو للمدير.")
    try:
        svc.set_builtin(db, user, bid, body.enabled)
    except svc.GlossaryError as e:
        _fail(e, 404)
    db.commit()
    return {"builtin": svc.builtins(db)}


@router.get("/export")
def export(format: str = "md", source_lang: str = "*", target_lang: str = "*",
           _: User = Depends(_viewer), db: Session = Depends(get_db)):
    from marsad.core import naming

    if format == "csv":
        body, ext, ctype = svc.export_csv(db), "csv", "text/csv; charset=utf-8"
    else:
        body, ext, ctype = svc.export_md(db, source_lang, target_lang), "md", "text/markdown; charset=utf-8"
    name = naming.file_name("قاموس", "قاموس المصطلحات", "", None, f".{ext}")
    return Response(("\ufeff" if ext == "csv" else "") + body, media_type=ctype, headers=naming.attachment(name))


class ImportIn(BaseModel):
    text: str = Field(min_length=1, max_length=500_000)
    source_lang: str = "*"
    target_lang: str = "*"


@router.post("/import")
def import_file(body: ImportIn, user: User = Depends(_viewer), db: Session = Depends(get_db)):
    rows = svc.parse(body.text, (body.source_lang or "*", body.target_lang or "*"))
    if not rows:
        raise HTTPException(422, "لم نجد مصطلحات في الملف. استعمل أقسام «لا يُترجم» و«المصطلح المفضّل» و«توجيهات الأسلوب»، "
                                 "أو ملف CSV بأعمدة kind,source_lang,target_lang,source_term,target_term,note.")
    out = svc.import_rows(db, user, _perms(user), rows)
    db.commit()
    return out


@router.get("/prefill")
def prefill(_: User = Depends(_viewer), db: Session = Depends(get_db)):
    """أسماء الجهات الرسمية التي في بيانات البرنامج باسميها معًا، مقترحة «مصطلحًا مفضّلًا»."""
    return {"suggestions": svc.official_prefill(db)}
