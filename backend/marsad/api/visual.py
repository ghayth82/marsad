"""أدوات التحقق البصري: «المكان والوقت» (الشمس والظل)، ولقطات الفيديو المفتاحية للبحث العكسي وإرفاقها دليلًا."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from marsad.api.deps import require
from marsad.audit import record
from marsad.db import get_db
from marsad.labs import media as lab
from marsad.labs import place_time as pt
from marsad.models import User
from marsad.models.claims import Claim, Evidence
from marsad.models.labs import MediaFile

router = APIRouter(prefix="/api/labs", tags=["labs"])
use = require("labs.use")
attach_perm = require("labs.use", "claims.create")


class PlaceTimeIn(BaseModel):
    lat: float
    lon: float
    date: str = Field(max_length=40)
    tz: str = Field(default=pt.DEFAULT_TZ, max_length=64)
    shadow_azimuth: float | None = None
    shadow_ratio: float | None = None
    precision: str = Field(default="متوسط", max_length=20)
    claimed: str | None = Field(default=None, max_length=40)
    exif_time: str | None = Field(default=None, max_length=40)
    media_id: int | None = None


class PlaceTimeAttachIn(PlaceTimeIn):
    claim_id: int
    note: str = Field(default="", max_length=2000)


def _compute(b: PlaceTimeIn) -> dict:
    try:
        pt.check_coords(b.lat, b.lon)
        return pt.analyze(b.lat, b.lon, b.date, b.tz, b.shadow_azimuth, b.shadow_ratio, b.precision, b.claimed, b.exif_time)
    except pt.PlaceTimeError as e:
        raise HTTPException(422, str(e)) from None


@router.post("/place-time")
def place_time(body: PlaceTimeIn, _: User = Depends(use)):
    """الأوقات المحتملة لصورة من ظلها في مكان وتاريخ، ومقارنتها بالوقت المدّعى ووقت الالتقاط. حساب محلي دون شبكة."""
    return _compute(body)


@router.post("/place-time/attach")
def place_time_attach(body: PlaceTimeAttachIn, user: User = Depends(attach_perm), db: Session = Depends(get_db)):
    """يُرفق الحساب كاملًا دليلًا في الشائعة بدرجة «مؤشر». يُعاد الحساب هنا فلا يُرفق إلا ما يحسبه البرنامج."""
    c = db.get(Claim, body.claim_id)
    if c is None:
        raise HTTPException(404, "الشائعة غير موجودة")
    r = _compute(body)
    m = db.get(MediaFile, body.media_id) if body.media_id else None
    comp = "؛ ".join(x["text"] for x in r["comparisons"])
    title = f"المكان والوقت (الشمس والظل): {r['summary']}"
    e = Evidence(claim_id=c.id, kind="check", title=title[:400], grade=pt.GRADE, note=body.note.strip() or comp,
                 url="", sha256=m.sha256 if m else "", added_by=user.id, is_conclusive=False,
                 data={"place_time": r, "grade_text": pt.GRADE_TEXT, "place": {"lat": body.lat, "lon": body.lon},
                       **({"media_id": m.id, "media_kind": m.kind} if m and m.kind != "keyframe" else {})})
    db.add(e)
    db.flush()
    record(db, user, "labs.place_time", "claim", c.id, after={"evidence_id": e.id, "date": r["inputs"]["date"]})
    db.commit()
    return {"evidence_id": e.id, "grade": pt.GRADE, "grade_text": pt.GRADE_TEXT, "claim_id": c.id, "summary": r["summary"]}


class KeyframesIn(BaseModel):
    every: float | None = Field(default=None, ge=0.5, le=3600)


@router.post("/media/{mid}/keyframes")
def refresh_keyframes(mid: int, body: KeyframesIn, user: User = Depends(use), db: Session = Depends(get_db)):
    """يعيد استخراج لقطات الفيديو بفاصل يختاره الصحفي (إضافة إلى تغيّر المشاهد)."""
    from marsad.api.labs import can_see, view

    m = db.get(MediaFile, mid)
    if m is None or m.kind != "video" or not can_see(db, m, user):
        raise HTTPException(404, "الفيديو غير موجود")
    if not lab.abs_path(m).exists():
        raise HTTPException(422, "ملف الفيديو غير موجود في مكان الحفظ. ارفعه مرة أخرى.")
    from marsad.labs import keyframes

    try:
        rows = keyframes.extract(lab.abs_path(m), m.duration, body.every)
    except keyframes.KeyframeError as e:
        raise HTTPException(422, str(e)) from None
    frames = lab.keyframes_check(db, m, rows, body.every)
    record(db, user, "labs.keyframes", "media", m.id, after={"frames": len(frames), "every": body.every})
    db.commit()
    db.refresh(m)
    return view(m, user)


class KeyframeAttachIn(BaseModel):
    claim_id: int
    note: str = Field(default="", max_length=2000)


def _mmss(t: float) -> str:
    return f"{int(t) // 60}:{int(t) % 60:02d}"


@router.post("/keyframes/{kid}/attach")
def keyframe_attach(kid: int, body: KeyframeAttachIn, user: User = Depends(attach_perm), db: Session = Depends(get_db)):
    """يُرفق لقطة من فيديو دليلًا في الشائعة (صورة يُبحث عن أصلها)، دون درجة: الحكم بعد البحث للصحفي."""
    from marsad.api.labs import can_see

    k = db.get(MediaFile, kid)
    if k is None or k.kind != "keyframe" or not can_see(db, k, user):
        raise HTTPException(404, "اللقطة غير موجودة")
    c = db.get(Claim, body.claim_id)
    if c is None:
        raise HTTPException(404, "الشائعة غير موجودة")
    parent = db.get(MediaFile, k.parent_id) if k.parent_id else None
    t = float((k.data or {}).get("t") or 0)
    dup = db.scalars(select(Evidence).where(Evidence.claim_id == c.id, Evidence.sha256 == k.sha256, Evidence.kind == "file")).first()
    if dup is not None:
        return {"evidence_id": dup.id, "claim_id": c.id, "already": True}
    name = parent.filename if parent and parent.filename else "فيديو"
    e = Evidence(claim_id=c.id, kind="file", title=f"لقطة من «{name}» عند {_mmss(t)}"[:400], url="", file_path=k.path, sha256=k.sha256,
                 grade="", note=body.note.strip(), added_by=user.id, is_conclusive=False,
                 data={"keyframe_id": k.id, "keyframe_t": t, "image_sha": k.sha256,
                       **({"media_id": parent.id, "media_kind": parent.kind} if parent else {})})
    db.add(e)
    db.flush()
    record(db, user, "labs.keyframe_attach", "claim", c.id, after={"keyframe_id": k.id, "evidence_id": e.id})
    db.commit()
    return {"evidence_id": e.id, "claim_id": c.id, "already": False}
