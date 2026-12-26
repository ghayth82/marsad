"""الشائعات المكررة والدمج، والنفي الرسمي الملصوق، وسجل النشر (Q2، الجولة الرابعة: E2، E3، r5 #9)."""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from marsad.api.deps import current_user, require
from marsad.claims import core
from marsad.claims import denial as dn
from marsad.claims import duplicates as dup
from marsad.claims import publications as pubs
from marsad.db import get_db
from marsad.models import User
from marsad.models.claims import Claim
from marsad.models.editorial import ClaimMerge
from marsad.rbac.service import effective_permissions

router = APIRouter(prefix="/api", tags=["claims-editorial"])
create = require("claims.create")
WORK = {"claims.create", "verdicts.propose", "verdicts.approve"}


def _worker(user: User = Depends(current_user)) -> User:
    if not (WORK & effective_permissions(user)):
        raise HTTPException(403, "لمن يعمل على الشائعات.")
    return user


def _editor(user: User = Depends(current_user)) -> User:
    if "verdicts.approve" not in effective_permissions(user):
        raise HTTPException(403, "دمج الشائعات وفكّه للمحرّر (من يعتمد الأحكام).")
    return user


def _claim(db: Session, cid: int) -> Claim:
    c = db.get(Claim, cid)
    if c is None:
        raise HTTPException(404, "الشائعة غير موجودة")
    return c


def _fail(e: Exception, code: int = 422):
    raise HTTPException(code, str(e)) from None


def editorial_view(db: Session, c: Claim, user: User | None = None) -> dict:
    """ما يُضاف إلى بطاقة الشائعة: المدموجة في أي شائعة، «تشبه #N»، الروايات، سجل الدمج، والنشر."""
    meta = c.meta or {}
    sim = meta.get("similar_to") or {}
    other = db.get(Claim, sim["id"]) if sim.get("id") else None
    can_edit = bool(user and "verdicts.approve" in effective_permissions(user))
    return {"merged_into": meta.get("merged_into"),
            "similar_to": dup.describe(db, other) | {"score": sim.get("score"), "how": sim.get("how")}
            if other is not None and other.status not in dup.CLOSED else None,
            "versions": meta.get("versions") or [], "merges": dup.merges_for(db, c), "can_merge": can_edit,
            "publications": pubs.view(db, c)}


# ---------- قبل الحفظ ----------

class CheckIn(BaseModel):
    text: str = Field(min_length=1, max_length=20000)


@router.post("/claims/intake-check")
def intake_check(body: CheckIn, _: User = Depends(_worker), db: Session = Depends(get_db)):
    """قبل حفظ شائعة من أي مدخل (الشائعات، «ابدأ بما لديك»، «وضع المهمة»، خبر مرصود): الشبيهة بصاحبها وحالتها،
    وهل النص نفي رسمي (فيُقترح ما يُتداول ويُعرض «أضفه دليلًا للشائعة #N»)."""
    t = body.text[:20000]
    d = dn.detect(t)
    out: dict = {"similar": dup.candidates(db, t), "denial": d}
    if d and d.get("circulating"):
        out["denial_matches"] = dup.candidates(db, d["circulating"])
    return out


# ---------- «ضمّها الآن» ----------

class VersionIn(BaseModel):
    text: str = Field(min_length=5, max_length=20000)
    url: str = Field("", max_length=1000)
    source: str = Field("", max_length=200)
    item_id: int | None = None


@router.post("/claims/{cid}/versions")
def add_version(cid: int, body: VersionIn, user: User = Depends(create), db: Session = Depends(get_db)):
    c = _claim(db, cid)
    try:
        row = dup.add_version(db, user, c, body.text, body.url, body.source, body.item_id)
    except core.ClaimError as e:
        _fail(e)
    db.commit()
    return {"ok": True, "version": row, "claim_id": c.id, "versions": len((c.meta or {}).get("versions") or [])}


class SimilarIn(BaseModel):
    other_id: int


@router.post("/claims/{cid}/similar-to")
def similar_to(cid: int, body: SimilarIn, user: User = Depends(create), db: Session = Depends(get_db)):
    """«سجّلها مستقلة»: علامة «تشبه #N» على شائعة محفوظة."""
    c, o = _claim(db, cid), _claim(db, body.other_id)
    dup.mark_similar(db, user, c, o)
    db.commit()
    return {"ok": True}


@router.delete("/claims/{cid}/similar-to")
def clear_similar(cid: int, user: User = Depends(_editor), db: Session = Depends(get_db)):
    """«ليست الشائعة نفسها»: تُزال العلامة."""
    from marsad.audit import record

    c = _claim(db, cid)
    old = (c.meta or {}).get("similar_to")
    c.meta = {k: v for k, v in (c.meta or {}).items() if k != "similar_to"}
    record(db, user, "claim.similar_clear", "claim", str(c.id), {"similar_to": (old or {}).get("id")}, None)
    db.commit()
    return {"ok": True}


# ---------- الدمج وفكّه ----------

class MergeIn(BaseModel):
    other_id: int  # الشائعة التي تُدمج في هذه
    keep_verdict_id: int | None = None
    leave_pending: bool = False
    note: str = Field("", max_length=1000)


@router.get("/claims/{cid}/merge-preview")
def merge_preview(cid: int, other_id: int, _: User = Depends(_editor), db: Session = Depends(get_db)):
    """ما سيحدث قبل الدمج: الشائعتان، وما سينتقل، وخلاف الحكمين إن وُجد."""
    s, x = _claim(db, cid), _claim(db, other_id)
    opts = dup.conflicts(db, s, x)
    return {"survivor": dup.describe(db, s), "merged": dup.describe(db, x), "conflict": opts,
            "can_leave": bool(opts) and not any(o["status"] == "approved" for o in opts),
            "moves": {"evidence": len(x.evidence), "verdicts": len(x.verdicts), "appearances": len(x.appearances),
                      "versions": 1 + len((x.meta or {}).get("versions") or [])},
            "unmerge_days": dup.UNMERGE_DAYS}


@router.post("/claims/{cid}/merge")
def merge(cid: int, body: MergeIn, user: User = Depends(_editor), db: Session = Depends(get_db)):
    s, x = _claim(db, cid), _claim(db, body.other_id)
    try:
        m = dup.merge(db, user, s, x, body.keep_verdict_id, body.leave_pending, body.note)
    except dup.MergeChoiceNeeded as e:
        return JSONResponse({"detail": str(e), "conflict": e.options, "can_leave": e.can_leave}, status_code=409)
    except core.ClaimError as e:
        _fail(e)
    db.commit()
    return {"ok": True, "merge_id": m.id, "survivor_id": s.id, "merged_id": x.id, "unmerge_days": dup.UNMERGE_DAYS}


@router.post("/claim-merges/{mid}/undo")
def unmerge(mid: int, user: User = Depends(_editor), db: Session = Depends(get_db)):
    m = db.get(ClaimMerge, mid)
    if m is None:
        raise HTTPException(404, "غير موجود")
    try:
        dup.unmerge(db, user, m)
    except core.ClaimError as e:
        _fail(e)
    db.commit()
    return {"ok": True, "survivor_id": m.survivor_id, "merged_id": m.merged_id}


# ---------- النفي الرسمي دليلًا ----------

class DenialIn(BaseModel):
    text: str = Field(min_length=10, max_length=20000)
    body: str = Field("", max_length=200)
    url: str = Field("", max_length=1000)
    grade: str = Field("", max_length=12)


@router.post("/claims/{cid}/denial-evidence")
def denial_evidence(cid: int, body: DenialIn, user: User = Depends(create), db: Session = Depends(get_db)):
    """«أضفه دليلًا للشائعة #N»: النفي الملصوق دليل «بيان رسمي» على الشائعة الموجودة، لا شائعة جديدة."""
    c = _claim(db, cid)
    if c.status in dup.CLOSED:
        raise HTTPException(422, "هذه الشائعة مدموجة أو مؤرشفة؛ افتح الشائعة الباقية.")
    info = dn.detect(body.text) or {}
    e = dn.add_as_evidence(db, user, c, body.text, body.body or info.get("body", ""), body.url, body.grade)
    db.commit()
    return {"ok": True, "evidence_id": e.id, "claim_id": c.id}


# ---------- سجل النشر ----------

class PublishIn(BaseModel):
    channel: str = Field(max_length=20)
    url: str = Field("", max_length=1000)
    at: datetime | None = None
    note: str = Field("", max_length=500)
    update_of: int | None = None


@router.get("/claims/{cid}/publications")
def publications(cid: int, _: User = Depends(_worker), db: Session = Depends(get_db)):
    return pubs.view(db, _claim(db, cid))


@router.post("/claims/{cid}/publications")
def add_publication(cid: int, body: PublishIn, user: User = Depends(_worker), db: Session = Depends(get_db)):
    c = _claim(db, cid)
    try:
        p = pubs.add(db, user, c, body.channel, body.url, body.at, body.note, body.update_of)
    except core.ClaimError as e:
        _fail(e)
    db.commit()
    return {"ok": True, "id": p.id, **pubs.view(db, c)}


@router.delete("/claims/{cid}/publications/{pid}")
def remove_publication(cid: int, pid: int, user: User = Depends(_editor), db: Session = Depends(get_db)):
    c = _claim(db, cid)
    try:
        pubs.remove(db, user, c, pid)
    except core.ClaimError as e:
        _fail(e, 404)
    db.commit()
    return pubs.view(db, c)
