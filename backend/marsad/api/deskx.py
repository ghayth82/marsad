"""واجهات أدوات المكتب (J5): فاحص الروابط، طقس ذلك اليوم، مكتب الانتخابات، الالتقاط من الميدان، المخاطر القانونية،
الحدث الجاري، مقتطف المقال، سرعة الاستجابة، حق الرد، والصفحات العامة (صفحة «كيف تحققنا» ونموذج البلاغات).

لا يُنشر شيء إلا بضغطة إنسان؛ كل ما هو «مؤشر» يُعرض للصحفي والقرار له.
"""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from marsad.api.deps import client_ip, current_user, read_upload
from marsad.audit import record
from marsad.db import get_db
from marsad.models import User
from marsad.models.claims import Claim, Evidence
from marsad.rbac.service import effective_permissions

router = APIRouter(prefix="/api", tags=["desk"])
public = APIRouter(tags=["public"])


def any_of(*permissions: str):
    def dep(user: User = Depends(current_user)) -> User:
        if not set(permissions) & effective_permissions(user):
            raise HTTPException(403, "لا تملك صلاحية لهذه الصفحة. اطلبها من المدير.")
        return user

    return dep


WORK = any_of("claims.create", "verdicts.propose", "verdicts.approve")
EDITOR = any_of("verdicts.approve")
ADMIN = any_of("system.manage", "users.manage")
LINKS = any_of("claims.create", "verdicts.propose", "verdicts.approve", "labs.use", "monitor.view")
LABS = any_of("labs.use")
FIELD = any_of("claims.create", "cases.create")
TEAM = any_of("stats.team")
SOURCES = any_of("sources.manage", "verdicts.approve")


def _tz(db: Session):
    from marsad.core.exports import context

    return context(db).tz


def _claim(db: Session, cid: int) -> Claim:
    c = db.get(Claim, cid)
    if c is None:
        raise HTTPException(404, "الشائعة غير موجودة")
    return c


# ---------- 1. فاحص الروابط ----------

class LinkIn(BaseModel):
    url: str = Field(min_length=3, max_length=2000)
    mode: str = "direct"  # direct | archive | offline («دون فتح»): r2 B10


class LinkAttachIn(LinkIn):
    claim_id: int


@router.post("/desk/link-check")
def link_check(body: LinkIn, _: User = Depends(LINKS), db: Session = Depends(get_db)):
    from marsad.deskx import links

    try:
        return links.inspect(db, body.url, mode=body.mode)
    except links.LinkError as e:
        raise HTTPException(422, str(e)) from None


@router.post("/desk/link-check/attach")
def link_attach(body: LinkAttachIn, user: User = Depends(any_of("claims.create")), db: Session = Depends(get_db)):
    from marsad.deskx import links

    c = _claim(db, body.claim_id)
    try:
        r = links.inspect(db, body.url, mode=body.mode)
    except links.LinkError as e:
        raise HTTPException(422, str(e)) from None
    e = Evidence(claim_id=c.id, kind="check", title=links.summary(r)[:400], url=r["url"][:1000], grade=links.GRADE,
                 note=r["note"], added_by=user.id, data={"link_check": r})
    db.add(e)
    db.flush()
    record(db, user, "link.check", "claim", str(c.id), None, {"evidence_id": e.id, "domain": r["domain"]})
    db.commit()
    return {"evidence_id": e.id, "claim_id": c.id}


# ---------- 2. طقس ذلك اليوم ----------

class WeatherIn(BaseModel):
    lat: float
    lon: float
    date: str = Field(max_length=40)
    tz: str = Field("Asia/Amman", max_length=64)
    claimed: str | None = Field(None, max_length=40)
    place: str = Field("", max_length=200)
    job: str | None = Field(None, max_length=100)


class WeatherAttachIn(WeatherIn):
    claim_id: int


@router.post("/labs/weather")
def weather(body: WeatherIn, _: User = Depends(LABS), db: Session = Depends(get_db)):
    from marsad.deskx import weather as w

    try:
        return w.check(db, body.lat, body.lon, body.date, body.tz, body.claimed, body.place, body.job)
    except w.WeatherError as e:
        raise HTTPException(422, str(e)) from None


@router.post("/labs/weather/attach")
def weather_attach(body: WeatherAttachIn, user: User = Depends(any_of("labs.use")), db: Session = Depends(get_db)):
    from marsad.deskx import weather as w

    if "claims.create" not in effective_permissions(user):
        raise HTTPException(403, "الإرفاق بالشائعة لمن يملك إنشاء الشائعات")
    c = _claim(db, body.claim_id)
    try:
        r = w.check(db, body.lat, body.lon, body.date, body.tz, body.claimed, body.place, body.job)
    except w.WeatherError as e:
        raise HTTPException(422, str(e)) from None
    if r["status"] != "ok":
        raise HTTPException(409, r.get("message") or "لا نتيجة بعد")
    e = Evidence(claim_id=c.id, kind="check", title=f"طقس ذلك اليوم: {r['verdict']}"[:400], grade=r["grade"],
                 note=" · ".join(r["lines"])[:2000], added_by=user.id,
                 data={"weather": r, "place": {"lat": body.lat, "lon": body.lon}, "source": r["source_name"], "terms": r["terms"]})
    db.add(e)
    db.flush()
    record(db, user, "weather.check", "claim", str(c.id), None, {"evidence_id": e.id, "date": r["date"], "source": r["source"]})
    db.commit()
    return {"evidence_id": e.id, "claim_id": c.id, "grade": r["grade"]}


class WeatherCfgIn(BaseModel):
    source: str | None = None
    era5_key: str | None = Field(None, max_length=200)
    enabled: bool | None = None


@router.get("/admin/weather")
def weather_cfg(_: User = Depends(LABS), db: Session = Depends(get_db)):
    from marsad.deskx import weather as w

    return w.settings(db)


@router.put("/admin/weather")
def weather_cfg_save(body: WeatherCfgIn, user: User = Depends(ADMIN), db: Session = Depends(get_db)):
    from marsad.deskx import weather as w

    try:
        s = w.save_settings(db, user, body.source, body.era5_key, body.enabled)
    except w.WeatherError as e:
        raise HTTPException(422, str(e)) from None
    record(db, user, "weather.config", "setting", w.SETTINGS, None, {"source": s["source"], "era5_key": s["era5_key"]})
    db.commit()
    return s


# ---------- 3. مكتب الانتخابات ----------

class SpeakerIn(BaseModel):
    entity_id: int | None = None
    name: str = Field("", max_length=300)


class ProfileIn(BaseModel):
    role: str = Field("", max_length=40)
    district: str = Field("", max_length=200)
    list_name: str = Field("", max_length=200)
    note: str = Field("", max_length=2000)


class SeasonIn(BaseModel):
    name: str = Field("الانتخابات", max_length=120)
    election_day: str = Field("", max_length=10)
    silence_from: str = Field("", max_length=10)


class DebateIn(BaseModel):
    title: str = Field("", max_length=300)
    speaker: str = Field("", max_length=300)
    entity_id: int | None = None


@router.get("/election")
def election_home(q: str = "", _: User = Depends(WORK), db: Session = Depends(get_db)):
    from marsad.deskx import election as el

    return {"season": el.season(db), "speakers": el.speakers(db, q), "roles": el.ROLES, "internal": el.INTERNAL}


@router.put("/election/season")
def election_season(body: SeasonIn, user: User = Depends(EDITOR), db: Session = Depends(get_db)):
    from marsad.deskx import election as el

    try:
        s = el.save_season(db, user, body.name, body.election_day, body.silence_from)
    except el.ElectionError as e:
        raise HTTPException(422, str(e)) from None
    record(db, user, "election.season", "setting", el.SEASON_KEY, None, body.model_dump())
    db.commit()
    return s


@router.post("/election/iec")
def election_iec(user: User = Depends(SOURCES), db: Session = Depends(get_db)):
    from marsad.deskx import election as el

    r = el.add_iec(db, user)
    db.commit()
    return r


@router.post("/election/debate")
def election_debate(body: DebateIn, user: User = Depends(WORK), db: Session = Depends(get_db)):
    from marsad import livesession
    from marsad.deskx import election as el

    try:
        s = el.debate_session(db, user, body.title, body.speaker, body.entity_id)
    except el.ElectionError as e:
        raise HTTPException(422, str(e)) from None
    db.commit()
    return {**livesession.view(db, s, with_segments=False), "link": f"/live-session/{s.id}"}


@router.get("/election/balance")
def election_balance(days: int | None = None, _: User = Depends(EDITOR), db: Session = Depends(get_db)):
    """«توازن التغطية»: للمحرّرين وحدهم، للمراجعة الذاتية، لا يُنشر ولا يُصدَّر (r5 #11)."""
    from marsad.deskx import election as el

    return el.balance(db, max(1, min(days, 730)) if days else None)


@router.get("/election/weekly")
def election_weekly(_: User = Depends(WORK), db: Session = Depends(get_db)):
    from marsad.deskx import election as el

    return el.weekly(db, _tz(db))


@router.put("/claims/{cid}/speaker")
def speaker_link(cid: int, body: SpeakerIn, user: User = Depends(WORK), db: Session = Depends(get_db)):
    from marsad.deskx import election as el

    c = _claim(db, cid)
    try:
        r = el.link(db, user, c, body.entity_id, body.name)
    except el.ElectionError as e:
        raise HTTPException(422, str(e)) from None
    db.commit()
    return r


@router.delete("/claims/{cid}/speaker")
def speaker_unlink(cid: int, user: User = Depends(WORK), db: Session = Depends(get_db)):
    from marsad.deskx import election as el

    el.unlink(db, user, _claim(db, cid))
    db.commit()
    return {"ok": True}


@router.get("/speakers/{eid}")
def speaker_page(eid: int, _: User = Depends(WORK), db: Session = Depends(get_db)):
    from marsad.deskx import election as el
    from marsad.models.analysis import Entity

    e = db.get(Entity, eid)
    if e is None:
        raise HTTPException(404, "غير موجود")
    return el.speaker_page(db, e, _tz(db))


@router.put("/speakers/{eid}")
def speaker_profile(eid: int, body: ProfileIn, user: User = Depends(WORK), db: Session = Depends(get_db)):
    from marsad.deskx import election as el
    from marsad.models.analysis import Entity

    e = db.get(Entity, eid)
    if e is None:
        raise HTTPException(404, "غير موجود")
    try:
        r = el.save_profile(db, user, e, body.role, body.district, body.list_name, body.note)
    except el.ElectionError as x:
        raise HTTPException(422, str(x)) from None
    db.commit()
    return r


# ---------- 4. من الميدان ----------

@router.post("/field/capture")
def field_capture(file: UploadFile = File(...), claim_id: int | None = Form(None), case_id: int | None = Form(None),
                  device_sha: str = Form(""), captured_at: str = Form(""), lat: float | None = Form(None),
                  lon: float | None = Form(None), accuracy: float | None = Form(None), client_id: str = Form(""),
                  note: str = Form(""), user: User = Depends(FIELD), db: Session = Depends(get_db)):
    from marsad.deskx import field

    perms = effective_permissions(user)
    if claim_id and "claims.create" not in perms:
        raise HTTPException(403, "الإرفاق بالشائعة لمن يملك إنشاء الشائعات")
    raw = read_upload(file, field.MAX, "الملف أكبر من 200 ميغابايت")
    try:
        r = field.capture(db, user, raw, file.filename or "field.jpg", claim_id=claim_id, case_id=case_id, device_sha=device_sha,
                          captured_at=captured_at, lat=lat, lon=lon, accuracy=accuracy, client_id=client_id, note=note)
    except field.FieldError as e:
        raise HTTPException(422, str(e)) from None
    db.commit()
    return r


@router.get("/field/media/{mid}/public-copy")
def field_public_copy(mid: int, _: User = Depends(LABS), db: Session = Depends(get_db)):
    from marsad.core import naming
    from marsad.deskx import field
    from marsad.labs.media import abs_path
    from marsad.models.labs import MediaFile

    m = db.get(MediaFile, mid)
    if m is None or m.kind != "image":
        raise HTTPException(404, "الصورة غير موجودة")
    try:
        out = field.public_copy(abs_path(m).read_bytes())
    except (OSError, ValueError) as e:
        raise HTTPException(422, f"تعذّر تجهيز النسخة: {e.__class__.__name__}") from None
    ext = ".png" if out[:4] == b"\x89PNG" else ".jpg"
    name = naming.file_name("نسخة للنشر دون بيانات الموقع", m.filename or "صورة", m.sha256, None, ext)
    return Response(out, media_type="image/png" if ext == ".png" else "image/jpeg", headers=naming.attachment(name))


# ---------- 6. المخاطر القانونية ----------

def _legal_target(db: Session, user: User, claim_id: int | None, case_id: int | None):
    if claim_id is not None:
        _claim(db, claim_id)
        if not {"claims.create", "verdicts.propose", "verdicts.approve"} & effective_permissions(user):
            raise HTTPException(403, "لا تملك صلاحية لهذه الصفحة. اطلبها من المدير.")
        return
    from marsad.cases import core as cases
    from marsad.models.cases import Case

    try:
        cases.require_access(db, db.get(Case, case_id), user, "view")
    except cases.CaseError as e:
        raise HTTPException(e.status, str(e)) from None


def _legal_list(db: Session, claim_id=None, case_id=None) -> dict:
    from marsad.deskx import legal

    tz = _tz(db)
    rows = legal.for_target(db, claim_id=claim_id, case_id=case_id)
    return {"risks": [legal.view(db, r, tz) for r in rows], "held": legal.is_held(db, claim_id, case_id),
            "kinds": legal.KINDS, "reviews": legal.REVIEW, "disclaimer": legal.DISCLAIMER}


@router.get("/claims/{cid}/legal")
def claim_legal(cid: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    _legal_target(db, user, cid, None)
    return _legal_list(db, claim_id=cid)


@router.get("/cases/{case_id}/legal")
def case_legal(case_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    _legal_target(db, user, None, case_id)
    return _legal_list(db, case_id=case_id)


def _legal_add(db, user, claim_id, case_id, kind, title, details, received, hold, review, file):
    from marsad.deskx import legal

    _legal_target(db, user, claim_id, case_id)
    if hold and "verdicts.approve" not in effective_permissions(user) and claim_id:
        raise HTTPException(403, "«الحفظ القانوني» يضعه المحرّر")
    raw = read_upload(file, legal.MAX_FILE, "الملف أكبر من 20 ميغابايت") if file is not None else None
    when = None
    if received:
        try:
            when = datetime.fromisoformat(received[:10]).replace(hour=12, tzinfo=_tz(db))
        except ValueError:
            raise HTTPException(422, "تاريخ الاستلام غير صحيح") from None
    try:
        r = legal.create(db, user, claim_id=claim_id, case_id=case_id, kind=kind, title=title, details=details, received_at=when,
                         hold=hold, review=review, raw=raw, filename=(file.filename if file is not None else "") or "")
    except legal.LegalError as e:
        raise HTTPException(422, str(e)) from None
    db.commit()
    return legal.view(db, r, _tz(db))


@router.post("/claims/{cid}/legal")
def claim_legal_add(cid: int, kind: str = Form("notice"), title: str = Form(""), details: str = Form(""), received: str = Form(""),
                    hold: bool = Form(False), review: str = Form(""), file: UploadFile | None = File(None),
                    user: User = Depends(current_user), db: Session = Depends(get_db)):
    return _legal_add(db, user, cid, None, kind, title, details, received, hold, review, file)


@router.post("/cases/{case_id}/legal")
def case_legal_add(case_id: int, kind: str = Form("notice"), title: str = Form(""), details: str = Form(""), received: str = Form(""),
                   hold: bool = Form(False), review: str = Form(""), file: UploadFile | None = File(None),
                   user: User = Depends(current_user), db: Session = Depends(get_db)):
    return _legal_add(db, user, None, case_id, kind, title, details, received, hold, review, file)


class LegalUpdateIn(BaseModel):
    hold: bool | None = None
    review: str | None = Field(None, max_length=12)
    review_note: str | None = Field(None, max_length=4000)
    close: bool | None = None


@router.put("/legal/{rid}")
def legal_update(rid: int, body: LegalUpdateIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    from marsad.deskx import legal
    from marsad.models.deskx import LegalRisk

    r = db.get(LegalRisk, rid)
    if r is None:
        raise HTTPException(404, "غير موجود")
    _legal_target(db, user, r.claim_id, r.case_id)
    if (body.hold is not None or body.close is not None) and r.claim_id and "verdicts.approve" not in effective_permissions(user):
        raise HTTPException(403, "«الحفظ القانوني» وإغلاق الخطر للمحرّر")
    try:
        legal.update(db, user, r, hold=body.hold, review=body.review, review_note=body.review_note, close=body.close)
    except legal.LegalError as e:
        raise HTTPException(422, str(e)) from None
    db.commit()
    return legal.view(db, r, _tz(db))


@router.get("/legal/{rid}/file")
def legal_file(rid: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    from marsad.core import naming
    from marsad.deskx import legal
    from marsad.models.deskx import LegalRisk

    r = db.get(LegalRisk, rid)
    if r is None or not r.file_path:
        raise HTTPException(404, "لا ملف")
    _legal_target(db, user, r.claim_id, r.case_id)
    try:
        raw = legal.read_file(r)
    except (OSError, ValueError) as e:
        raise HTTPException(410, f"تعذّر فتح الملف: {e.__class__.__name__}") from None
    record(db, user, "legal.file", "legal_risk", str(r.id))
    db.commit()
    return Response(raw, media_type="application/octet-stream", headers=naming.attachment(r.file_name or "وثيقة"))


@router.get("/legal")
def legal_register(_: User = Depends(EDITOR), db: Session = Depends(get_db)):
    from marsad.deskx import legal

    tz = _tz(db)
    rows = [legal.view(db, r, tz) for r in legal.register(db) if r.claim_id]  # التحقيقات السرية تبقى في صفحاتها
    return {"risks": rows, "disclaimer": legal.DISCLAIMER}


# ---------- 7. الحدث الجاري ----------

class CrisisIn(BaseModel):
    title: str = Field(min_length=3, max_length=300)
    kind: str = "other"


class CrisisUpdateIn(BaseModel):
    title: str | None = Field(None, max_length=300)
    known: str | None = Field(None, max_length=8000)
    unknown: str | None = Field(None, max_length=8000)
    status: str | None = None
    kind: str | None = None  # يُصحَّح النوع بعد الفتح
    rules: dict | None = None  # {keywords, places, since}: ما يطابقها يُقترح للإضافة بضغطة


class CrisisLinkIn(BaseModel):
    kind: str
    ref_id: int
    note: str = Field("", max_length=500)


class EntryIn(BaseModel):
    text: str = Field(min_length=5, max_length=2000)


class ApproveEntryIn(BaseModel):
    privacy_ok: bool = False
    names: dict[str, str] | None = None  # {الاسم: «مواطن»/«مواطنة»/«شخص» أو "keep"} كما في فحص خصوصية البطاقة (r5 B9)


class PublicIn(BaseModel):
    public: bool


def _event(db: Session, eid: int):
    from marsad.models.deskx import CrisisEvent

    e = db.get(CrisisEvent, eid)
    if e is None:
        raise HTTPException(404, "الحدث غير موجود")
    return e


@router.get("/crisis")
def crisis_list(_: User = Depends(WORK), db: Session = Depends(get_db)):
    from marsad.deskx import crisis
    from marsad.models.deskx import CrisisEvent

    tz = _tz(db)
    rows = db.scalars(select(CrisisEvent).order_by(CrisisEvent.status, CrisisEvent.updated_at.desc()).limit(100)).all()
    return {"events": [crisis.view(db, e, tz, full=False) for e in rows], "kinds": crisis.KINDS, "link_kinds": crisis.LINK_KINDS}


@router.post("/crisis")
def crisis_create(body: CrisisIn, user: User = Depends(WORK), db: Session = Depends(get_db)):
    from marsad.deskx import crisis

    try:
        e = crisis.create(db, user, body.title, body.kind)
    except crisis.CrisisError as x:
        raise HTTPException(422, str(x)) from None
    db.commit()
    return crisis.view(db, e, _tz(db))


@router.get("/crisis/active")
def crisis_active(_: User = Depends(WORK), db: Session = Depends(get_db)):
    """الأحداث المفتوحة للشريط على الرئيسية وصفحة الشائعات (r5 #7)."""
    from marsad.deskx import crisis

    return {"events": crisis.active_banner(db)}


@router.get("/crisis/{eid}/suggestions")
def crisis_suggestions(eid: int, _: User = Depends(WORK), db: Session = Depends(get_db)):
    """ما يطابق كلمات الحدث وأماكنه منذ بدايته ولم يُضف بعد: يُضاف بضغطة، ولا يُضاف شيء وحده."""
    from marsad.deskx import crisis

    return crisis.suggestions(db, _event(db, eid))


@router.get("/crisis/{eid}")
def crisis_get(eid: int, _: User = Depends(WORK), db: Session = Depends(get_db)):
    from marsad.deskx import crisis

    return crisis.view(db, _event(db, eid), _tz(db))


@router.put("/crisis/{eid}")
def crisis_update(eid: int, body: CrisisUpdateIn, user: User = Depends(WORK), db: Session = Depends(get_db)):
    from marsad.deskx import crisis

    e = _event(db, eid)
    if body.status is not None and "verdicts.approve" not in effective_permissions(user) and e.created_by != user.id:
        raise HTTPException(403, "يغلق الحدث المحرّر أو من فتحه")
    try:
        crisis.update(db, user, e, title=body.title, known=body.known, unknown=body.unknown, status=body.status,
                      kind=body.kind, rules=body.rules)
    except crisis.CrisisError as x:
        raise HTTPException(422, str(x)) from None
    db.commit()
    return crisis.view(db, e, _tz(db))


@router.post("/crisis/{eid}/links")
def crisis_link(eid: int, body: CrisisLinkIn, user: User = Depends(WORK), db: Session = Depends(get_db)):
    from marsad.deskx import crisis

    e = _event(db, eid)
    if body.kind == "case":
        from marsad.cases import core as cases
        from marsad.models.cases import Case

        try:
            cases.require_access(db, db.get(Case, body.ref_id), user, "view")
        except cases.CaseError as x:
            raise HTTPException(x.status, str(x)) from None
    try:
        crisis.add_link(db, user, e, body.kind, body.ref_id, body.note)
    except crisis.CrisisError as x:
        raise HTTPException(422, str(x)) from None
    db.commit()
    return crisis.view(db, e, _tz(db))


@router.delete("/crisis/{eid}/links/{lid}")
def crisis_unlink(eid: int, lid: int, user: User = Depends(WORK), db: Session = Depends(get_db)):
    from marsad.deskx import crisis

    e = _event(db, eid)
    try:
        crisis.remove_link(db, user, e, lid)
    except crisis.CrisisError as x:
        raise HTTPException(404, str(x)) from None
    db.commit()
    return crisis.view(db, e, _tz(db))


@router.post("/crisis/{eid}/entries")
def crisis_entry(eid: int, body: EntryIn, user: User = Depends(WORK), db: Session = Depends(get_db)):
    from marsad.deskx import crisis

    e = _event(db, eid)
    try:
        crisis.add_entry(db, user, e, body.text)
    except crisis.CrisisError as x:
        raise HTTPException(422, str(x)) from None
    db.commit()
    return crisis.view(db, e, _tz(db))


def _entry(db: Session, xid: int):
    from marsad.models.deskx import CrisisEntry

    x = db.get(CrisisEntry, xid)
    if x is None:
        raise HTTPException(404, "غير موجود")
    return x


@router.post("/crisis/entries/{xid}/approve")
def crisis_entry_approve(xid: int, body: ApproveEntryIn, user: User = Depends(EDITOR), db: Session = Depends(get_db)):
    from marsad.deskx import crisis

    x = _entry(db, xid)
    try:
        crisis.approve_entry(db, user, x, body.privacy_ok, body.names)
    except crisis.CrisisError as e:
        raise HTTPException(409, str(e)) from None
    db.commit()
    return crisis.view(db, _event(db, x.event_id), _tz(db))


@router.post("/crisis/{eid}/summary/approve")
def crisis_summary_approve(eid: int, body: ApproveEntryIn, user: User = Depends(EDITOR), db: Session = Depends(get_db)):
    """«ما نعرفه / ما لم يُتحقق منه بعد» للصفحة العامة: يعتمده محرّر (r5 B9)."""
    from marsad.deskx import crisis

    e = _event(db, eid)
    try:
        crisis.approve_summary(db, user, e, body.privacy_ok)
    except crisis.CrisisError as x:
        raise HTTPException(409, str(x)) from None
    db.commit()
    return crisis.view(db, e, _tz(db))


@router.delete("/crisis/{eid}/summary")
def crisis_summary_withdraw(eid: int, user: User = Depends(EDITOR), db: Session = Depends(get_db)):
    from marsad.deskx import crisis

    e = _event(db, eid)
    crisis.withdraw_summary(db, user, e)
    db.commit()
    return crisis.view(db, e, _tz(db))


@router.post("/crisis/entries/{xid}/withdraw")
def crisis_entry_withdraw(xid: int, user: User = Depends(EDITOR), db: Session = Depends(get_db)):
    from marsad.deskx import crisis

    x = _entry(db, xid)
    crisis.withdraw_entry(db, user, x)
    db.commit()
    return crisis.view(db, _event(db, x.event_id), _tz(db))


@router.put("/crisis/{eid}/public")
def crisis_public(eid: int, body: PublicIn, user: User = Depends(EDITOR), db: Session = Depends(get_db)):
    from marsad.deskx import crisis, pages

    if body.public and not pages.settings(db)["verdict_pages"]:
        raise HTTPException(409, "الصفحات العامة متوقفة. يفعّلها المدير من «الإدارة ← الصفحات العامة».")
    e = crisis.set_public(db, user, _event(db, eid), body.public)
    db.commit()
    return crisis.view(db, e, _tz(db))


@router.get("/crisis/{eid}/handover")
def crisis_handover(eid: int, user: User = Depends(WORK), db: Session = Depends(get_db)):
    from marsad.deskx import crisis

    return {"text": crisis.handover(db, user, _event(db, eid), _tz(db))}


# ---------- لوحة المكتب على بطاقة الشائعة ----------

@router.get("/claims/{cid}/desk")
def claim_desk(cid: int, user: User = Depends(WORK), db: Session = Depends(get_db)):
    from marsad.deskx import crisis, election, legal, pages, reply_right

    c = _claim(db, cid)
    tz = _tz(db)
    page = pages.page_for(db, c)
    events = [crisis.view(db, e, tz, full=False) for e in crisis.active_for_claim(db, c.id)]
    return {"speaker": election.speaker_of(db, c), "suggestions": election.suggestions(db, c), "roles": election.ROLES,
            "reply_right": reply_right.status(db, c), "held": legal.is_held(db, claim_id=c.id),
            "legal_count": len(legal.for_target(db, claim_id=c.id)), "crisis": events,
            "page": pages.page_view(db, page) if page else None, "pages": pages.settings(db),
            "approved": any(v.status == "approved" for v in c.verdicts)}


# ---------- 8. مقتطف المقال ----------

@router.get("/claims/{cid}/article-snippet")
def article_snippet(cid: int, url: str = "", _: User = Depends(WORK), db: Session = Depends(get_db)):
    from marsad.deskx import public, snippet

    c = _claim(db, cid)
    try:
        return snippet.build(db, c, url)
    except public.NotReviewed as e:
        raise HTTPException(409, str(e)) from None
    except ValueError as e:
        raise HTTPException(422, str(e)) from None


# ---------- 9. سرعة الاستجابة ----------

@router.get("/stats/turnaround")
def turnaround(days: int = 30, start: str | None = None, end: str | None = None, _: User = Depends(TEAM), db: Session = Depends(get_db)):
    from marsad.analytics import core as an
    from marsad.deskx import turnaround as ta

    try:
        s, e = an.period(days, start, end)
    except ValueError:
        raise HTTPException(422, "التاريخ بصيغة 2026-11-01") from None
    return ta.compute(db, s, e)


# ---------- 10. حق الرد ----------

@router.get("/desk/reply-pending")
def reply_pending(_: User = Depends(WORK), db: Session = Depends(get_db)):
    from marsad.deskx import reply_right

    return {"claims": reply_right.pending(db), "message": reply_right.MESSAGE}


# ---------- الصفحات العامة ----------

class PagesIn(BaseModel):
    verdict_pages: bool | None = None
    tip_form: bool | None = None
    public_base: str | None = Field(None, max_length=300)  # «عنوان الصفحات العامة» (r5 B11)
    allowed_numbers: list[str] | None = Field(None, max_length=30)  # «أرقام رسمية مسموحة» في النص العام (r5 B9)


@router.get("/admin/public-pages")
def pages_cfg(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """الإعداد كاملًا للمحرّر والمدير؛ لمن يعمل على الشائعات عنوان الصفحات العامة وحده (لروابط QR)، ولغيرهم لا شيء (r3 #13)."""
    from marsad.deskx import pages

    perms = effective_permissions(user)
    v = pages.settings_view(db)
    if {"verdicts.approve", "system.manage", "users.manage"} & perms:
        return v
    if {"claims.create", "verdicts.propose", "monitor.view"} & perms:
        return {k: v[k] for k in ("public_base", "public_base_warning", "verdict_pages", "tip_form") if k in v}
    raise HTTPException(403, "لا تملك صلاحية لهذه الصفحة. اطلبها من المدير.")


@router.put("/admin/public-pages")
def pages_cfg_save(body: PagesIn, user: User = Depends(ADMIN), db: Session = Depends(get_db)):
    from marsad.deskx import pages

    try:
        s = pages.save_settings(db, user, **body.model_dump())
    except pages.PageError as e:
        raise HTTPException(422, str(e)) from None
    record(db, user, "public_pages.config", "setting", pages.PAGES_KEY, None, s)
    db.commit()
    return s


@router.post("/claims/{cid}/public-page")
def verdict_page_publish(cid: int, user: User = Depends(EDITOR), db: Session = Depends(get_db)):
    from marsad.deskx import pages, public as pub

    c = _claim(db, cid)
    try:
        p = pages.publish(db, user, c)
    except pub.NotReviewed as e:
        raise HTTPException(409, str(e)) from None
    except pages.PageError as e:
        raise HTTPException(409, str(e)) from None
    db.commit()
    return pages.page_view(db, p)


@router.delete("/claims/{cid}/public-page")
def verdict_page_revoke(cid: int, user: User = Depends(EDITOR), db: Session = Depends(get_db)):
    from marsad.deskx import pages

    try:
        pages.revoke(db, user, _claim(db, cid))
    except pages.PageError as e:
        raise HTTPException(404, str(e)) from None
    db.commit()
    return {"ok": True}


def _html(body: str | None, status: int = 200, db: Session | None = None) -> HTMLResponse:
    from marsad.deskx import pages

    if body is None:
        if db is not None:
            from marsad.core.public_page import unavailable

            return unavailable(db)
        raise HTTPException(404, "غير موجود")
    return HTMLResponse(body, status_code=status, headers=pages.CSP)


def _closed(db: Session):
    """صفحة عامة مغلقة أو رابط غير صالح: صفحة عربية مقروءة لا JSON."""
    from marsad.core.public_page import unavailable

    return unavailable(db)


@public.get("/public/v/{token}", include_in_schema=False)
def public_verdict(token: str, request: Request, db: Session = Depends(get_db)):
    from marsad.api.deps import SESSION_COOKIE
    from marsad.core.public_page import is_preview_bot
    from marsad.deskx import pages

    target = pages.redirect_for(db, token[:64])  # رابط قديم قبل أن يصير الرابط ثابتًا: إلى الصفحة الحالية (r5 B3)
    if target:
        return RedirectResponse(target, status_code=302)
    # برامج معاينة الروابط (واتساب، إكس، تيليغرام…) والمستخدمون الداخلون لا يُعدّون مشاهدات (r5 B13)
    count = not is_preview_bot(request.headers.get("user-agent", "")) and not request.cookies.get(SESSION_COOKIE)
    html = pages.verdict_html(db, token[:64], count=count)
    if html and count:
        from marsad.reach import public as reach_pub

        reach_pub.count_verdict(db, request, token[:64])  # أعداد مجمّعة لـ«أثر هذا الحكم»: يوم وقناة فقط (r5 N3)
    try:
        db.commit()
    except Exception:  # noqa: BLE001 — العدّاد لا يمنع العرض
        db.rollback()
    return _html(html, db=db)


@public.get("/public/live/{token}", include_in_schema=False)
def public_live(token: str, request: Request, db: Session = Depends(get_db)):
    from marsad.deskx import crisis, pages
    from marsad.models.deskx import CrisisEvent

    if not pages.settings(db)["verdict_pages"]:
        return _closed(db)
    e = db.scalar(select(CrisisEvent).where(CrisisEvent.public_token == token[:64]))
    if e is None:
        return _closed(db)
    from marsad.reach import public as reach_pub

    reach_pub.count_view(db, request, "live", e.id)
    try:
        db.commit()
    except Exception:  # noqa: BLE001 — العدّاد لا يمنع العرض
        db.rollback()
    return _html(crisis.public_html(db, e, _tz(db)))


@public.get("/public/tip", include_in_schema=False)
def public_tip_form(db: Session = Depends(get_db)):
    from marsad.deskx import pages

    if not pages.settings(db)["tip_form"]:
        return _closed(db)
    return _html(pages.tip_form_html(db), db=db)


@public.post("/public/tip", include_in_schema=False)
def public_tip_submit(request: Request, text: str = Form(""), link: str = Form(""), contact: str = Form(""), website: str = Form(""),
                      image: UploadFile | None = File(None), confirm: str = Form(""), form_token: str = Form(""),
                      answer: str = Form(""), db: Session = Depends(get_db)):
    from marsad.deskx import pages

    if not pages.settings(db)["tip_form"]:
        return _closed(db)
    if not confirm and not website.strip() and not (image is not None and image.filename):  # «قد تكون هذه هي» قبل الإرسال (r1 N2)
        from marsad.reach import public as reach_pub

        sug = reach_pub.tip_suggestions_page(db, text, link, contact)
        if sug:
            return _html(sug, db=db)
    from marsad.deskx import abuse  # من موقع آخر، أو برمز نموذج مفقود أو سريع أو مستعمل: يُرفض (K2)

    vals = {"text": text, "link": link, "contact": contact}
    if abuse.cross_site(request.headers, request.headers.get("host", ""), _public_base(db)):
        record(db, None, "tip.blocked", "tip", "", None, {"why": "cross_site"})
        db.commit()
        return _html(pages.tip_form_html(db, "لا نقبل البلاغ إلا من صفحة النموذج نفسها. افتحها ثم أرسل.", vals), 403, db=db)
    if not website.strip():  # حقل البرامج الآلية يُعالج كما كان (رد كأن شيئًا لم يحدث)
        try:
            abuse.check(form_token, answer)
        except abuse.Blocked as e:
            if not pages.rate_ok(client_ip(request), "tip-bad", 30):
                return _html(pages.tip_form_html(db, "أرسلت بلاغات كثيرة في وقت قصير. حاول ثانية بعد ساعة.", vals), 429, db=db)
            return _html(pages.tip_form_html(db, str(e), vals), 422, db=db)
    raw = None
    if image is not None and image.filename:
        f = image.file
        f.seek(0, 2)
        if f.tell() > pages.TIP_IMAGE_MAX:
            return _html(pages.tip_form_html(db, "الصورة أكبر من 8 ميغابايت.", {"text": text, "link": link, "contact": contact}), 413, db=db)
        f.seek(0)
        raw = f.read(pages.TIP_IMAGE_MAX + 1) or None
    code, err = pages.submit_tip(db, client_ip(request), text, link, contact, website, raw, image.filename if image else "")
    if err:
        return _html(pages.tip_form_html(db, err, {"text": text, "link": link, "contact": contact}), 429 if "كثيرة" in err else 422, db=db)
    if code is None:
        return _html(pages.tip_done_html(db, "—"))  # حقل البرامج الآلية: لا يُحفظ شيء
    record(db, None, "tip.web", "tip", code)
    db.commit()
    return RedirectResponse(f"/public/tip/status/{code}?new=1", status_code=303)


def _public_base(db: Session) -> str:
    try:
        from marsad.core import public_page as pp

        return pp.public_base(db) or ""
    except Exception:  # noqa: BLE001 — دون عنوان عام مضبوط يُقارن بعنوان الطلب وحده
        return ""


@public.get("/public/tip/status", include_in_schema=False)
def public_tip_lookup(request: Request, code: str = "", db: Session = Depends(get_db)):
    from marsad.deskx import pages

    if not pages.settings(db)["tip_form"]:
        return _closed(db)
    if code.strip():
        return RedirectResponse(f"/public/tip/status/{code.strip()[:12]}", status_code=303)
    return _html(pages.tip_status_html(db, "", client_ip(request)), db=db)


@public.get("/public/tip/status/{code}", include_in_schema=False)
def public_tip_status(code: str, request: Request, new: int = 0, db: Session = Depends(get_db)):
    from marsad.deskx import pages

    if not pages.settings(db)["tip_form"]:
        return _closed(db)
    if new:
        return _html(pages.tip_done_html(db, code[:12]), db=db)
    return _html(pages.tip_status_html(db, code[:12], client_ip(request)), db=db)
