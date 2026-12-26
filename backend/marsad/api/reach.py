"""واجهات الوصول والتفاعل وقدرات التحقق الجديدة (K6، 25 ديسمبر 2026).

لا يُنشر شيء ولا يُرسل إلا بضغطة إنسان؛ كل ما هو «مؤشر» يُعرض للصحفي والقرار له.
"""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from marsad.api.deps import client_ip, current_user, read_upload
from marsad.api.deskx import ADMIN, EDITOR, LABS, WORK, _claim, any_of
from marsad.audit import record
from marsad.db import get_db
from marsad.models import User
from marsad.reach import core

router = APIRouter(prefix="/api", tags=["reach"])
try:  # أسماء الفحوص الجديدة في المختبر
    from marsad.api import labs as _labs

    _labs.LABELS.update({"compare": "مقارنة بصورة أصلية", "quant": "جداول الضغط (أين حُفظت آخر مرة؟)", "ghost": "خرائط «الشبح» (ضغط مزدوج، مؤشر فقط)",
                         "noise": "بقايا الضجيج (مؤشر فقط)", "ai_local": "الكاشف المحلي للصور المولّدة (مؤشر)"})
except (ImportError, AttributeError):
    pass
public = APIRouter(tags=["public"])
RATINGS = any_of("ratings.view", "sources.manage", "cases.create")
CSP = {"Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; img-src data:; form-action 'self'; base-uri 'none'",
       "Referrer-Policy": "no-referrer", "Cache-Control": "no-store"}


def _base(request: Request, db: Session) -> str:
    return core.base_url(db, str(request.base_url))


def _zip(raw: bytes, name: str) -> Response:
    from marsad.core import naming

    return Response(raw, media_type="application/zip", headers=naming.attachment(name))


# ---------- الإعدادات ----------

class ReachIn(BaseModel):
    feedback: bool | None = None
    share_links: bool | None = None
    about_page: bool | None = None
    public_search: bool | None = None
    index: bool | None = None
    links_mode: str | None = Field(None, max_length=10)
    license: str | None = Field(None, max_length=80)
    tts: bool | None = None
    ai_detectors: bool | None = None
    landmarks: bool | None = None


@router.get("/reach/settings")
def reach_settings(request: Request, _: User = Depends(current_user), db: Session = Depends(get_db)):
    from marsad.reach import aidetect, cards, export, tts

    s = core.settings(db)
    base = core.base_url(db, "")
    return {**s, "base_url": base, "base_local": core.base_is_local(base) if base else True,
            "has_logo": cards.logo_bytes(db) is not None, "static": export.static_status(db),
            "tts_status": tts.availability(), "ai_status": aidetect.availability(s["ai_detectors"])}


@router.put("/reach/settings")
def reach_settings_save(body: ReachIn, request: Request, user: User = Depends(ADMIN), db: Session = Depends(get_db)):
    s = core.save(db, user, body.model_dump())
    record(db, user, "reach.config", "setting", core.KEY, None, s)
    db.commit()
    return reach_settings(request, user, db)


# ---------- على بطاقة الشائعة ----------

@router.get("/reach/claims/{cid}")
def claim_reach(cid: int, _: User = Depends(WORK), db: Session = Depends(get_db)):
    from marsad.deskx import pages
    from marsad.models.reach import CardCode
    from marsad.observatory import public_out
    from marsad.reach import cards, cues

    c = _claim(db, cid)
    out: dict = {"impact": cards.impact(db, c), "cues": cues.find(c.text), "alt": "", "codes": [], "og_card": False,
                 "settings": core.settings(db)}
    try:
        out["alt"] = cards.alt_text(db, c)
        out["privacy_needed"] = public_out.review(db, c)["needs_review"]
    except ValueError:
        out["privacy_needed"] = True
    out["codes"] = [{"code": k.code, "size": k.size, "verdict_id": k.verdict_id}
                    for k in db.scalars(select(CardCode).where(CardCode.claim_id == c.id).order_by(CardCode.id.desc()).limit(10))]
    out["og_card"] = cards.og_card_file(db, c) is not None
    p = pages.page_for(db, c)
    out["page"] = {"path": f"/public/v/{p.token}"} if p else None
    out["has_logo"] = cards.logo_bytes(db) is not None
    out["media"], out["stamp_blocked"] = _stamp_media(db, c)
    return out


def _stamp_media(db: Session, c) -> tuple[dict | None, str]:
    """صورة الشائعة من المختبر للبطاقة المختومة (نسخة دون EXIF)، إلا لشائعات «حدث جارٍ» (ضحايا وقاصرون)."""
    from marsad.deskx import crisis
    from marsad.models.labs import MediaFile

    mid = next(((e.data or {}).get("media_id") for e in c.evidence if (e.data or {}).get("media_id")), None)
    m = db.get(MediaFile, int(mid)) if mid else None
    if m is None or m.kind != "image":
        return None, ""
    if crisis.active_for_claim(db, c.id):
        return {"id": m.id, "url": ""}, "الشائعة من «حدث جارٍ»: لا تُضاف صورتها إلى البطاقة (قد تكشف ضحايا أو قاصرين)."
    return {"id": m.id, "url": f"/api/field/media/{m.id}/public-copy", "note": ""}, ""


class CodeIn(BaseModel):
    size: str = Field("square", max_length=10)


@router.post("/reach/claims/{cid}/card-code")
def card_code(cid: int, body: CodeIn, request: Request, user: User = Depends(WORK), db: Session = Depends(get_db)):
    from marsad.reach import cards

    try:
        k = cards.issue(db, user, _claim(db, cid), body.size)
    except cards.CardError as e:
        raise HTTPException(409, str(e)) from None
    db.commit()
    base = core.base_url(db, "")
    return {"code": k.code, "check_url": f"{base}/public/check?code={k.code}" if base and not core.base_is_local(base) else "",
            "check_path": f"/public/check?code={k.code}"}


@router.post("/reach/claims/{cid}/og-card")
def og_card(cid: int, file: UploadFile = File(...), user: User = Depends(EDITOR), db: Session = Depends(get_db)):
    from marsad.reach import cards

    raw = read_upload(file, cards.CARD_MAX, "صورة المعاينة أكبر من 1 ميغابايت.")
    try:
        r = cards.save_og_card(db, user, _claim(db, cid), raw)
    except cards.CardError as e:
        raise HTTPException(422, str(e)) from None
    db.commit()
    return r


@router.post("/reach/claims/{cid}/voice")
def voice_reply(cid: int, user: User = Depends(WORK), db: Session = Depends(get_db)):
    """«رد صوتي» (تجريبي): نص الرد بالحقيقة أولًا بعد فحص الخصوصية، يُسمع قبل الإرسال اليدوي."""
    from marsad.core import naming
    from marsad.observatory import public_out
    from marsad.reach import tts

    if not core.settings(db)["tts"]:
        raise HTTPException(409, "الرد الصوتي متوقف. يفعّله المدير من «الإدارة ← الوصول والتفاعل».")
    c = _claim(db, cid)
    try:
        public_out.require_reviewed(db, c)
        b = public_out.build(db, c)
    except public_out.PrivacyPending as e:
        raise HTTPException(409, str(e)) from None
    except ValueError as e:
        raise HTTPException(409, str(e)) from None
    try:
        raw = tts.synth(b["whatsapp"])
    except RuntimeError as e:
        raise HTTPException(409, str(e)) from None
    record(db, user, "public.voice", "claim", str(c.id))
    db.commit()
    name = naming.file_name("رد صوتي", f"شائعة {c.id}", "", None, ".ogg")
    return Response(raw, media_type="audio/ogg", headers=naming.attachment(name))


class TextIn(BaseModel):
    text: str = Field(..., max_length=20000)


@router.post("/reach/cues")
def manipulation_cues(body: TextIn, _: User = Depends(current_user)):
    from marsad.reach import cues

    return cues.find(body.text)


# ---------- الشعار ----------

@router.get("/reach/logo")
def logo(_: User = Depends(current_user), db: Session = Depends(get_db)):
    from marsad.reach import cards

    r = cards.logo_bytes(db)
    if r is None:
        raise HTTPException(404, "لا شعار")
    return Response(r[0], media_type=r[1], headers={"Cache-Control": "private, max-age=300", "X-Content-Type-Options": "nosniff"})


@router.put("/reach/logo")
def logo_save(file: UploadFile = File(...), user: User = Depends(ADMIN), db: Session = Depends(get_db)):
    from marsad.reach import cards

    raw = read_upload(file, cards.LOGO_MAX, "الشعار أكبر من 512 كيلوبايت.")
    try:
        r = cards.save_logo(db, user, raw)
    except cards.CardError as e:
        raise HTTPException(422, str(e)) from None
    db.commit()
    return r


@router.delete("/reach/logo")
def logo_remove(user: User = Depends(ADMIN), db: Session = Depends(get_db)):
    from marsad.reach import cards

    cards.remove_logo(db, user)
    db.commit()
    return {"has_logo": False}


# ---------- التنبيه المسبق ----------

class PrebunkIn(BaseModel):
    title: str | None = Field(None, max_length=200)
    technique: str | None = Field(None, max_length=24)
    text: str | None = Field(None, max_length=3000)
    tip: str | None = Field(None, max_length=600)


def _prebunk(db: Session, pid: int):
    from marsad.models.reach import Prebunk

    p = db.get(Prebunk, pid)
    if p is None:
        raise HTTPException(404, "التنبيه غير موجود")
    return p


@router.get("/reach/prebunks")
def prebunks(_: User = Depends(WORK), db: Session = Depends(get_db)):
    from marsad.models.reach import Prebunk
    from marsad.reach import prebunk as pb

    rows = db.scalars(select(Prebunk).where(Prebunk.status != "withdrawn").order_by(Prebunk.id.desc()).limit(100)).all()
    return {"prebunks": [pb.view(db, p) for p in rows], "techniques": pb.TECHNIQUES, "upcoming": pb.upcoming(db)}


@router.post("/reach/prebunks")
def prebunk_create(body: PrebunkIn, user: User = Depends(WORK), db: Session = Depends(get_db)):
    from marsad.reach import prebunk as pb

    try:
        p = pb.create(db, user, body.title or "", body.technique or "", body.text or "", body.tip or "")
    except pb.PrebunkError as e:
        raise HTTPException(422, str(e)) from None
    db.commit()
    return pb.view(db, p)


@router.post("/reach/prebunks/from-season/{sid}")
def prebunk_from_season(sid: int, user: User = Depends(WORK), db: Session = Depends(get_db)):
    from marsad.reach import prebunk as pb

    try:
        p = pb.draft_from_season(db, user, sid)
    except pb.PrebunkError as e:
        raise HTTPException(404, str(e)) from None
    db.commit()
    return pb.view(db, p)


@router.put("/reach/prebunks/{pid}")
def prebunk_update(pid: int, body: PrebunkIn, user: User = Depends(WORK), db: Session = Depends(get_db)):
    from marsad.reach import prebunk as pb

    try:
        p = pb.update(db, user, _prebunk(db, pid), **body.model_dump())
    except pb.PrebunkError as e:
        raise HTTPException(409, str(e)) from None
    db.commit()
    return pb.view(db, p)


@router.post("/reach/prebunks/{pid}/approve")
def prebunk_approve(pid: int, user: User = Depends(EDITOR), db: Session = Depends(get_db)):
    from marsad.reach import prebunk as pb

    try:
        p = pb.approve(db, user, _prebunk(db, pid))
    except pb.PrebunkError as e:
        raise HTTPException(409, str(e)) from None
    db.commit()
    return pb.view(db, p)


@router.post("/reach/prebunks/{pid}/withdraw")
def prebunk_withdraw(pid: int, user: User = Depends(EDITOR), db: Session = Depends(get_db)):
    from marsad.reach import prebunk as pb

    p = pb.withdraw(db, user, _prebunk(db, pid))
    db.commit()
    return pb.view(db, p)


@router.get("/reach/prebunks/{pid}/outputs")
def prebunk_outputs(pid: int, _: User = Depends(WORK), db: Session = Depends(get_db)):
    from marsad.reach import prebunk as pb

    return pb.outputs(db, _prebunk(db, pid))


# ---------- التصدير ----------

@router.get("/reach/static-export")
def static_status(_: User = Depends(EDITOR), db: Session = Depends(get_db)):
    from marsad.reach import export

    return export.static_status(db)


@router.post("/reach/static-export")
def static_export(request: Request, user: User = Depends(EDITOR), db: Session = Depends(get_db)):
    from marsad.reach import export

    try:
        raw, name, info = export.build_static(db, user, _base(request, db))
    except ValueError as e:
        raise HTTPException(409, str(e)) from None
    db.commit()
    r = _zip(raw, name)
    if info.get("saved"):
        from urllib.parse import quote

        r.headers["X-Marsad-Saved"] = quote(info["saved"])
    return r


@router.post("/reach/static-export/uploaded")
def static_uploaded(user: User = Depends(EDITOR), db: Session = Depends(get_db)):
    from marsad.reach import export

    try:
        r = export.mark_uploaded(db, user)
    except ValueError as e:
        raise HTTPException(409, str(e)) from None
    db.commit()
    return r


@router.post("/reach/republish-kit")
def republish(request: Request, days: int = 7, user: User = Depends(EDITOR), db: Session = Depends(get_db)):
    from marsad.reach import export

    raw, name, n = export.republish_kit(db, user, days, _base(request, db))
    db.commit()
    r = _zip(raw, name)
    r.headers["X-Marsad-Count"] = str(n)
    return r


# ---------- شبكات المواقع ----------

class ScanIn(BaseModel):
    outlet_ids: list[int] | None = None


@router.get("/reach/networks")
def networks(_: User = Depends(RATINGS), db: Session = Depends(get_db)):
    from marsad.reach import networks as nw

    return {"groups": nw.groups(db), "note": "مؤشر داخلي: موقعان يشتركان في حساب إعلانات أو تحليلات قد يديرهما الطرف نفسه، "
                                              "أو يستعملان شركة التطوير نفسها. لا يُنشر ولا يكفي وحده."}


@router.post("/reach/networks/scan")
def networks_scan(body: ScanIn, user: User = Depends(any_of("sources.manage", "verdicts.approve", "ratings.configure")),
                  db: Session = Depends(get_db)):
    from marsad.reach import networks as nw

    r = nw.scan(db, body.outlet_ids)
    record(db, user, "reach.networks_scan", "setting", "site_signals", None, r)
    db.commit()
    return {**r, "groups": nw.groups(db)}


# ---------- البث الصوتي ----------

class AudioIn(BaseModel):
    title: str = Field("", max_length=200)
    url: str = Field(..., max_length=1000)
    kind: str = Field("podcast", max_length=10)
    windows: str = Field("", max_length=100)


class AudioUpd(BaseModel):
    active: bool | None = None
    windows: str | None = Field(None, max_length=100)


@router.get("/reach/audio-sources")
def audio_sources(_: User = Depends(WORK), db: Session = Depends(get_db)):
    from marsad import livesession
    from marsad.models.reach import AudioSource
    from marsad.reach import audio

    return {"sources": [audio.view(s) for s in db.scalars(select(AudioSource).order_by(AudioSource.id))],
            "transcription": livesession.availability()}


@router.post("/reach/audio-sources")
def audio_add(body: AudioIn, user: User = Depends(any_of("sources.manage", "verdicts.approve")), db: Session = Depends(get_db)):
    from marsad.reach import audio

    try:
        s = audio.add(db, user, body.title, body.url, body.kind, body.windows)
    except audio.AudioError as e:
        raise HTTPException(422, str(e)) from None
    db.commit()
    return audio.view(s)


@router.put("/reach/audio-sources/{sid}")
def audio_update(sid: int, body: AudioUpd, user: User = Depends(any_of("sources.manage", "verdicts.approve")), db: Session = Depends(get_db)):
    from marsad.models.reach import AudioSource
    from marsad.reach import audio

    s = db.get(AudioSource, sid)
    if s is None:
        raise HTTPException(404, "المصدر غير موجود")
    if body.windows is not None:
        try:
            audio.parse_windows(body.windows)
        except audio.AudioError as e:
            raise HTTPException(422, str(e)) from None
        s.windows = body.windows.strip()
    if body.active is not None:
        s.active = body.active
    record(db, user, "audio_source.update", "audio_source", str(s.id), None, {"active": s.active})
    db.commit()
    return audio.view(s)


@router.post("/reach/audio-sources/{sid}/run")
def audio_run(sid: int, user: User = Depends(WORK), db: Session = Depends(get_db)):
    from marsad.models.reach import AudioSource
    from marsad.monitor.fetch import FetchError
    from marsad.reach import audio

    s = db.get(AudioSource, sid)
    if s is None:
        raise HTTPException(404, "المصدر غير موجود")
    if s.kind != "podcast":
        raise HTTPException(409, "البث المباشر يُسجَّل وحده في نوافذه. للتجربة الآن استعمل «الجلسة المباشرة» بالميكروفون.")
    try:
        r = audio.run_podcast(db, s)
    except (audio.AudioError, FetchError) as e:
        s.last_error = str(e)[:300]
        db.commit()
        raise HTTPException(409, str(e)) from None
    s.last_run, s.last_error = datetime.now(timezone.utc), ""
    db.commit()
    return r


# ---------- المختبرات ----------

def _media(db: Session, mid: int, user: User):
    from marsad.api.labs import _get

    m = _get(db, mid, user)
    if m.kind != "image":
        raise HTTPException(422, "هذه الأداة للصور فقط.")
    return m


@router.post("/labs/media/{mid}/location-view")
def location_view(mid: int, user: User = Depends(LABS), db: Session = Depends(get_db)):
    """صورة من بلاغ عام: موقع التقاطها قد يكون بيت المبلّغ، فيُخفى خلف ضغطة تُسجَّل في سجل العمليات (r5 N11)."""
    from marsad.api.labs import _get

    m = _get(db, mid, user)
    record(db, user, "labs.location_view", "media", str(m.id), None, {"origin": m.origin})
    db.commit()
    return {"ok": True}


@router.post("/labs/compare")
def compare_images(a: int = Form(...), b: int = Form(...), user: User = Depends(LABS), db: Session = Depends(get_db)):
    """«قارن صورتين»: a الأصل، b المشتبه بها. تُحفظ النتيجة فحصًا على b."""
    from marsad.labs import compare, media as lab

    ma, mb = _media(db, a, user), _media(db, b, user)
    try:
        r = compare.compare(lab.abs_path(ma).read_bytes(), lab.abs_path(mb).read_bytes())
    except OSError:
        raise HTTPException(404, "تعذّر فتح إحدى الصورتين.") from None
    files = {}
    for k, raw in r.pop("images").items():
        _rel, sha = lab._store(raw, ".gif" if k == "flicker" else ".png")
        files[k] = sha
    result = {**r, "files": files, "original_id": ma.id, "original_sha256": ma.sha256, "suspect_sha256": mb.sha256}
    for c in [c for c in mb.checks if c.check == "compare" and (c.result or {}).get("original_id") == ma.id]:
        mb.checks.remove(c)
    lab._add(db, mb, "compare", r["grade"], " ".join(r["findings"]), result)
    record(db, user, "labs.compare", "media", str(mb.id), None, {"original": ma.id, "grade": r["grade"]})
    db.commit()
    return result


@router.post("/labs/media/{mid}/forensics")
def forensics(mid: int, user: User = Depends(LABS), db: Session = Depends(get_db)):
    """فحوص إضافية: جداول التكميم، وخرائط «الشبح»، وبقايا الضجيج. كلها مؤشر بصري."""
    from marsad.labs import compare, media as lab

    m = _media(db, mid, user)
    raw = lab.abs_path(m).read_bytes()
    for c in [c for c in m.checks if c.check in ("quant", "ghost", "noise")]:
        m.checks.remove(c)
    q = compare.quant_tables(raw)
    if q.get("available"):
        lab._add(db, m, "quant", "مؤشر", q["summary"], q)
    out = {"quant": q}
    try:
        g = compare.ghost_map(raw)
        _r, sha = lab._store(g.pop("image"), ".png")
        lab._add(db, m, "ghost", g["grade"], g["summary"], {**g, "heatmap_sha": sha})
        n = compare.noise_map(raw)
        _r, sha2 = lab._store(n.pop("image"), ".png")
        lab._add(db, m, "noise", n["grade"], n["summary"], {**n, "heatmap_sha": sha2})
        out.update({"ghost": {**g, "sha": sha}, "noise": {**n, "sha": sha2}})
    except Exception:  # noqa: BLE001 — صورة لا تُفك: تبقى جداول التكميم وحدها
        pass
    record(db, user, "labs.forensics", "media", str(m.id))
    db.commit()
    return out


class ShadowPhoto(BaseModel):
    when: str = Field(..., max_length=40)  # تاريخ ووقت الالتقاط بتوقيت المكان المفترض أو UTC
    tz: str = Field("UTC", max_length=40)
    height: float = Field(..., gt=0, lt=10000)
    shadow: float = Field(..., gt=0, lt=100000)
    azimuth: float | None = Field(None, ge=0, lt=360)


class ShadowIn(BaseModel):
    photos: list[ShadowPhoto] = Field(..., min_length=1, max_length=2)


@router.post("/labs/shadow")
def shadow_ring(body: ShadowIn, _: User = Depends(LABS)):
    from zoneinfo import ZoneInfo

    from marsad.labs import shadow

    rows = []
    for p in body.photos:
        try:
            t = datetime.fromisoformat(p.when)
            if t.tzinfo is None:
                t = t.replace(tzinfo=ZoneInfo(p.tz or "UTC"))
        except (ValueError, KeyError):
            raise HTTPException(422, "اكتب التاريخ والوقت بصيغة صحيحة، مثل 2026-06-21T09:30.") from None
        rows.append({"when_utc": t.astimezone(timezone.utc), "height": p.height, "shadow": p.shadow, "azimuth": p.azimuth})
    try:
        return shadow.locate(rows)
    except ValueError as e:
        raise HTTPException(422, str(e)) from None


class YtIn(BaseModel):
    url: str = Field(..., max_length=500)
    page: bool = False


@router.post("/labs/youtube")
def youtube(body: YtIn, _: User = Depends(LABS)):
    from marsad.monitor.fetch import FetchError
    from marsad.reach import youtube as yt

    try:
        out = yt.thumbnails(body.url)
    except ValueError as e:
        raise HTTPException(422, str(e)) from None
    if body.page:
        try:
            out["facts"] = yt.fetch_facts(body.url)
        except FetchError as e:
            out["facts_error"] = f"تعذّر فتح صفحة الفيديو: {e}"
    return out


@router.post("/labs/media/{mid}/ai-local")
def ai_local(mid: int, user: User = Depends(LABS), db: Session = Depends(get_db)):
    from marsad.labs import media as lab
    from marsad.reach import aidetect

    m = _media(db, mid, user)
    a = aidetect.availability(core.settings(db)["ai_detectors"])
    if not a["available"]:
        raise HTTPException(409, a["reason"])
    r = aidetect.detect(lab.abs_path(m))
    for c in [c for c in m.checks if c.check == "ai_local"]:
        m.checks.remove(c)
    lab._add(db, m, "ai_local", r["grade"], r["summary"], r)
    record(db, user, "labs.ai_local", "media", str(m.id), None, {"score": r["score"]})
    db.commit()
    return r


@router.get("/labs/landmarks")
def landmarks_info(_: User = Depends(LABS), db: Session = Depends(get_db)):
    from marsad.reach import landmarks as lm

    return {"enabled": core.settings(db)["landmarks"], **lm.stats(db)}


class LandIn(BaseModel):
    q: str = Field(..., max_length=300)
    radius: int = Field(200, ge=20, le=2000)


@router.post("/labs/landmarks/search")
def landmarks_search(body: LandIn, _: User = Depends(LABS), db: Session = Depends(get_db)):
    from marsad.reach import landmarks as lm

    if not core.settings(db)["landmarks"]:
        raise HTTPException(409, "البحث بالمعالم متوقف. يفعّله المدير ويستورد مستخرج OpenStreetMap من «الإدارة ← الوصول والتفاعل».")
    try:
        return lm.search(db, body.q, body.radius)
    except ValueError as e:
        raise HTTPException(422, str(e)) from None


@router.post("/admin/landmarks/import")
def landmarks_import(file: UploadFile = File(...), user: User = Depends(ADMIN), db: Session = Depends(get_db)):
    from marsad.reach import landmarks as lm

    name = file.filename or "extract.osm"
    if not name.lower().endswith((".osm", ".xml", ".geojson", ".json")):
        raise HTTPException(422, "ارفع ملف .osm أو .geojson (مستخرج صغير مثل الأردن والجوار).")
    try:
        r = lm.import_file(db, file.file, name)
    except Exception:  # noqa: BLE001 — ملف تالف
        db.rollback()
        raise HTTPException(422, "تعذّرت قراءة الملف. تأكد أنه ملف OSM XML أو GeoJSON غير مضغوط.") from None
    record(db, user, "reach.landmarks_import", "setting", "osm_features", None, r)
    db.commit()
    return {**r, **lm.stats(db)}


# ---------- الصفحات العامة الجديدة ----------

def _html(body: str | None, db: Session, status: int = 200) -> HTMLResponse:
    if body is None:
        from marsad.core.public_page import unavailable

        return unavailable(db)
    return HTMLResponse(body, status_code=status, headers=CSP)


@public.get("/public/about", include_in_schema=False)
def public_about(request: Request, db: Session = Depends(get_db)):
    from marsad.reach import public as rp

    return _html(rp.about_html(db, _base(request, db)), db)


@public.get("/public/check", include_in_schema=False)
def public_check(request: Request, code: str = "", db: Session = Depends(get_db)):
    from marsad.deskx import pages
    from marsad.reach import public as rp

    if not pages.settings(db)["verdict_pages"]:
        return _html(None, db)
    if code and not pages.rate_ok(client_ip(request), "check", pages.LOOKUP_PER_HOUR):
        return _html(rp.shell(db, "تحقق من بطاقة", "<h1>تحقق من بطاقة</h1><p class='box red'>محاولات كثيرة. حاول بعد ساعة.</p>"), db, 429)
    return _html(rp.check_html(db, code), db)


@public.get("/public/search", include_in_schema=False)
def public_search(request: Request, q: str = "", db: Session = Depends(get_db)):
    from marsad.deskx import pages
    from marsad.reach import public as rp
    from marsad.reach import search as rs

    if not rs.enabled(db):
        return _html(None, db)
    if q.strip() and not pages.rate_ok(client_ip(request), "search", rs.SEARCH_PER_HOUR):
        return _html(rp.shell(db, "ابحث في أحكامنا", "<h1>ابحث في أحكامنا</h1><p class='box red'>محاولات كثيرة. حاول بعد ساعة.</p>"), db, 429)
    return _html(rp.search_html(db, q, _base(request, db)), db)


@public.get("/public/p/{token}", include_in_schema=False)
def public_prebunk(token: str, request: Request, db: Session = Depends(get_db)):
    from marsad.deskx import pages
    from marsad.models.reach import Prebunk
    from marsad.reach import public as rp

    if not pages.settings(db)["verdict_pages"]:
        return _html(None, db)
    html = rp.prebunk_html(db, token, _base(request, db))
    if html:
        p = db.scalar(select(Prebunk).where(Prebunk.token == token[:64]))
        rp.count_view(db, request, "prebunk", p.id)
        try:
            db.commit()
        except Exception:  # noqa: BLE001 — العدّاد لا يمنع العرض
            db.rollback()
    return _html(html, db)


@public.get("/public/card/{token}.png", include_in_schema=False)
def public_card(token: str, request: Request, db: Session = Depends(get_db)):
    from marsad.deskx import pages
    from marsad.reach import cards
    from marsad.reach import public as rp

    if not pages.settings(db)["verdict_pages"]:
        raise HTTPException(404, "غير موجود")
    r = rp.resolve_verdict(db, f"/public/v/{token[:64]}")
    f = cards.og_card_file(db, r[0]) if r else None
    if f is None:
        raise HTTPException(404, "غير موجود")
    path, etag = f
    if etag and request.headers.get("if-none-match") == f'"{etag}"':
        return Response(status_code=304)
    return FileResponse(path, media_type="image/png", headers={"ETag": f'"{etag}"', "Cache-Control": "public, max-age=3600",
                                                               "X-Content-Type-Options": "nosniff"})


@public.get("/public/share/{scope}/{key}/{net}", include_in_schema=False)
def public_share(scope: str, key: str, net: str, request: Request, db: Session = Depends(get_db)):
    from marsad.deskx import pages
    from marsad.reach import public as rp

    if not pages.settings(db)["verdict_pages"] or not core.settings(db)["share_links"]:
        return _html(None, db)
    url = rp.share_resolve(db, scope, key[:64], net, _base(request, db))
    if url is None:
        return _html(None, db)
    try:
        db.commit()
    except Exception:  # noqa: BLE001
        db.rollback()
    return RedirectResponse(url, status_code=303)


@public.post("/public/feedback/{scope}/{key}", include_in_schema=False)
def public_feedback(scope: str, key: str, request: Request, helpful: str = Form(""), where: str = Form(""), db: Session = Depends(get_db)):
    from marsad.deskx import pages
    from marsad.reach import public as rp

    if not pages.settings(db)["verdict_pages"] or not core.settings(db)["feedback"]:
        return _html(None, db)
    from marsad.core.public_page import public_base
    from marsad.deskx import abuse

    # من صفحة موقع آخر (نموذج مخفي يضغط عن كل زائر): لا يُعدّ (r3 #12)
    if abuse.cross_site(request.headers, request.headers.get("host", ""), _safe_base(db, public_base)):
        return RedirectResponse(f"/public/v/{key[:64]}", status_code=303)
    if not pages.rate_ok(client_ip(request), "feedback", 20, 60):
        back = f"/public/v/{key[:64]}?thanks=1"
        return RedirectResponse(back, status_code=303)
    back = rp.feedback(db, scope, key[:64], helpful[:4], where[:8])
    if back is None:
        return _html(None, db)
    db.commit()
    return RedirectResponse(back, status_code=303)


def _safe_base(db: Session, fn) -> str:
    try:
        return fn(db) or ""
    except Exception:  # noqa: BLE001 — دون عنوان عام مضبوط يُقارن بعنوان الطلب وحده
        return ""


# ---------- الإضافات على كل صفحة عامة ----------

def install(app) -> None:
    """يضيف إلى كل صفحة HTML عامة (بعد بنائها، قراءة فقط): معاينة المشاركة، تعريف الحكم، روابط المشاركة، «هل ساعدك هذا؟»،
    وروابط التذييل. لا يكتب شيئًا في القاعدة."""

    @app.middleware("http")
    async def reach_decorate(request: Request, call_next):
        resp = await call_next(request)
        path = request.url.path
        if request.method != "GET" or not path.startswith("/public/") or not resp.headers.get("content-type", "").startswith("text/html"):
            return resp
        body = b""
        async for chunk in resp.body_iterator:
            body += chunk
        headers = {k: v for k, v in resp.headers.items() if k.lower() != "content-length"}
        try:
            from starlette.concurrency import run_in_threadpool

            html = body.decode("utf-8")
            out = await run_in_threadpool(_decorate_sync, path, html, dict(request.query_params), str(request.base_url))
            body = out.encode("utf-8")
        except Exception:  # noqa: BLE001 — الصفحة الأصلية كما هي
            pass
        return Response(body, status_code=resp.status_code, headers=headers, media_type=None)


def _decorate_sync(path: str, html: str, query: dict, base: str) -> str:
    from marsad.db import get_db as _get_db
    from marsad.reach import public as rp

    gen = _get_db()
    db = next(gen)
    try:
        return rp.decorate(db, path, html, query, core.base_url(db, base))
    finally:
        db.rollback()
        try:
            next(gen)
        except StopIteration:
            pass
