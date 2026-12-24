"""مختبر الصور والفيديو (الشاشة 7) ومختبر الصوت (الشاشة 8) وحاسبة الشمس."""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from marsad.api.deps import require
from marsad.audit import record
from marsad.core.paths import data_file, ensure_storage
from marsad.db import get_db
from marsad.labs import media as lab  # noqa: E402
from marsad.labs import sun
from marsad.models import User
from marsad.models.claims import Claim, Evidence
from marsad.models.labs import MediaFile

router = APIRouter(prefix="/api/labs", tags=["labs"])
use = require("labs.use")


def _parse_when(s: str | None) -> datetime | None:
    if not s:
        return None
    try:
        d = datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        raise HTTPException(422, "صيغة التاريخ غير صحيحة") from None
    if d.tzinfo is None:
        from datetime import timezone

        d = d.replace(tzinfo=timezone.utc)
    return d


def view(m: MediaFile) -> dict:
    return {"id": m.id, "kind": m.kind, "mime": m.mime, "filename": m.filename, "size": m.size, "sha256": m.sha256,
            "phash": m.phash, "width": m.width, "height": m.height, "duration": m.duration, "origin": m.origin, "url": m.url,
            "seen_at": m.seen_at.isoformat(), "overall": lab.overall(m),
            "checks": [{"id": c.id, "check": c.check, "label": LABELS.get(c.check, c.check), "grade": c.grade, "summary": _summary(c), "result": c.result}
                       for c in m.checks],
            "reverse_links": lab.reverse_search_links(m.url), "reused": bool(getattr(m, "reused", False)),
            "seen_before": _seen(m), "found_earlier": (m.data or {}).get("found_earlier", [])}


def _seen(m: MediaFile) -> list[dict]:
    """«شوهدت من قبل»: الشائعات التي فيها الملف نفسه أو صورة شبيهة جدًا به دليلًا."""
    from sqlalchemy.orm import object_session

    from marsad.labs import seen

    db = object_session(m)
    return seen.for_media(db, m) if db is not None else []


def _summary(c) -> str:
    if c.check == "transcript" and not (c.result or {}).get("available"):
        return "غير مفعّل بعد: يحتاج محرك تفريغ الكلام إلى نص، ويضيفه المدير"
    return c.summary


def _get(db: Session, mid: int) -> MediaFile:
    m = db.get(MediaFile, mid)
    if m is None or m.kind == "keyframe":
        raise HTTPException(404, "غير موجود")
    return m


URL_MAX = 200 * 1024 * 1024  # ملف يُنزَّل من رابط لفحصه (أكبر من هذا يُنزَّل يدويًا ثم يُرفع)


@router.post("/media")
def upload(file: UploadFile | None = File(None), url: str = Form(""), claimed_at: str = Form(""), claim_id: int | None = Form(None),
                 note: str = Form(""), user: User = Depends(use), db: Session = Depends(get_db)):
    """يفحص ملفًا. مع claim_id (من بطاقة الادّعاء): يُقارن بتاريخ ظهور الادّعاء ويُرفق دليلًا في الخطوة نفسها."""
    claimed = _parse_when(claimed_at)
    claim = None
    if claim_id is not None:
        from marsad.rbac.service import effective_permissions

        if "claims.create" not in effective_permissions(user):
            raise HTTPException(403, "لا تملك صلاحية إضافة الأدلة. اطلبها من المدير.")
        claim = db.get(Claim, claim_id)
        if claim is None:
            raise HTTPException(404, "الادّعاء غير موجود")
        claimed = claimed or claim.first_seen_at
    tmp_path = None
    raw = b""
    if file is not None:
        from pathlib import Path

        from marsad.core import jobs

        # الملف يُنسخ إلى مجلد مؤقت ويُفحص من القرص: فيديو 600 ميغابايت لا يُحمَّل كله في الذاكرة
        tmp, size = jobs.spool(file, lab.VIDEO_MAX,
                               "الملف أكبر من الحد (600 ميغابايت). قصّ الفيديو أو التسجيل إلى الجزء المهم ثم أعد المحاولة.")
        tmp_path = Path(tmp)
        name = file.filename or ""
        if not size:
            tmp_path.unlink(missing_ok=True)
            raise HTTPException(422, "الملف فارغ")
    elif url.startswith(("http://", "https://")):
        from marsad.monitor.fetch import FetchError, get

        try:
            r = get(url, check_robots=False, max_bytes=URL_MAX)  # رابط يضعه الصحفي بنفسه لفحصه، لا زحف
        except FetchError as e:
            if e.code == "too_large":
                raise HTTPException(422, "الملف في الرابط أكبر من 200 ميغابايت. نزّله على جهازك وقصّه إلى الجزء المهم ثم ارفعه.") from None
            raise HTTPException(422, str(e)) from None
        if r.status_code >= 400:
            raise HTTPException(422, f"الرابط أعاد الرمز {r.status_code}")
        raw, name = r.content, url.split("?")[0].rsplit("/", 1)[-1]
    else:
        raise HTTPException(422, "ارفع ملفًا أو ضع رابطًا")
    if tmp_path is None and not raw:
        raise HTTPException(422, "الملف فارغ")
    try:
        m = lab.ingest(db, None if tmp_path else raw, name, path=tmp_path, origin="upload" if file is not None else "url", url=url,
                       user_id=user.id, run=False)
        if not m.reused or not m.checks or claimed is not None:  # الملف نفسه فُحص من قبل: تُعرض نتيجته دون إعادة
            lab.analyze(db, m, claimed)
    except lab.LabError as e:
        db.rollback()
        raise HTTPException(422, str(e)) from None
    finally:
        if tmp_path is not None:
            tmp_path.unlink(missing_ok=True)
    record(db, user, "labs.check", "media", m.id, after={"sha256": m.sha256, "kind": m.kind, "reused": m.reused})
    out = view(m)
    if claim is not None:
        out["attached"] = _attach(db, user, m, claim, note)
    db.commit()
    return out


def _sample_image() -> bytes:
    """صورة تجريبية مرسومة (ليست صورة حقيقية) فيها بيانات وصفية، ليرى المستخدم الجديد كيف تظهر نتائج الفحص."""
    import io

    from PIL import Image, ImageDraw

    im = Image.new("RGB", (1200, 800), (135, 190, 235))
    d = ImageDraw.Draw(im)
    d.ellipse((930, 80, 1050, 200), fill=(255, 220, 90))
    d.rectangle((0, 560, 1200, 800), fill=(120, 160, 90))
    d.polygon([(150, 560), (420, 300), (690, 560)], fill=(170, 150, 130))
    d.rectangle((760, 420, 1010, 560), fill=(235, 235, 235), outline=(60, 60, 60), width=4)
    d.text((790, 470), "MARSAD DEMO", fill=(40, 40, 40))
    ex = Image.Exif()
    ex[0x010F], ex[0x0110], ex[0x0131] = "Marsad Demo", "Sample Camera", "Marsad sample generator"
    ex[0x0132] = "2026:01:15 10:30:00"
    ifd = ex.get_ifd(0x8769)
    ifd[0x9003] = "2026:01:15 10:30:00"
    gps = ex.get_ifd(0x8825)
    gps[1], gps[2], gps[3], gps[4] = "N", (31.0, 57.0, 0.0), "E", (35.0, 55.0, 48.0)
    out = io.BytesIO()
    im.save(out, "JPEG", quality=88, exif=ex)
    return out.getvalue()


@router.post("/media/sample")
def sample(user: User = Depends(use), db: Session = Depends(get_db)):
    """«جرّب بمثال»: يفحص صورة تجريبية جاهزة كأي ملف مرفوع."""
    try:
        m = lab.ingest(db, _sample_image(), "مثال-تجريبي.jpg", origin="upload", user_id=user.id, run=False)
        lab.analyze(db, m, None)
    except lab.LabError as e:
        db.rollback()
        raise HTTPException(422, str(e)) from None
    db.commit()
    return view(m)


@router.get("/media")
def recent(kind: str | None = None, limit: int = 30, _: User = Depends(use), db: Session = Depends(get_db)):
    stmt = select(MediaFile).where(MediaFile.kind != "keyframe").order_by(MediaFile.id.desc()).limit(max(1, min(limit, 100)))
    if kind:
        stmt = stmt.where(MediaFile.kind == kind)
    return [{"id": m.id, "kind": m.kind, "filename": m.filename, "seen_at": m.seen_at.isoformat(), "grade": lab.overall(m)["grade"]}
            for m in db.scalars(stmt)]


@router.get("/media/{mid}")
def one(mid: int, _: User = Depends(use), db: Session = Depends(get_db)):
    return view(_get(db, mid))


@router.post("/media/{mid}/recheck")
def recheck(mid: int, claimed_at: str = Form(""), user: User = Depends(use), db: Session = Depends(get_db)):
    m = _get(db, mid)
    lab.analyze(db, m, _parse_when(claimed_at))
    db.commit()
    return view(m)


@router.get("/files/{sha}")
def raw_file(sha: str, _: User = Depends(use), db: Session = Depends(get_db)):
    """ملف من الأرشيف (الأصل، أو لقطة، أو خريطة تحليل الضغط) ببصمته."""
    if len(sha) != 64 or not all(c in "0123456789abcdef" for c in sha):
        raise HTTPException(404, "غير موجود")
    from marsad.models.labs import MediaFile

    m = db.scalars(select(MediaFile).where(MediaFile.sha256 == sha)).first()
    hits = [lab.abs_path(m)] if m and lab.abs_path(m).exists() else []
    if not hits:  # ملف مشتق داخلي (خريطة تحليل، لقطة) محفوظ ببصمته
        root = ensure_storage().archive / "media" / sha[:2]
        hits = list(root.glob(f"{sha}.*")) if root.exists() else []
    if not hits:
        raise HTTPException(404, "غير موجود")
    return FileResponse(hits[0], headers={"X-Content-Type-Options": "nosniff", "Content-Security-Policy": "default-src 'none'"})


@router.post("/audio/compare")
def compare(a: int = Form(...), b: int = Form(...), _: User = Depends(use), db: Session = Depends(get_db)):
    ma, mb = _get(db, a), _get(db, b)
    if ma.kind not in ("audio", "video") or mb.kind not in ("audio", "video"):
        raise HTTPException(422, "المقارنة بين تسجيلين صوتيين")
    fa, fb = lab.fingerprint_of(ma), lab.fingerprint_of(mb)
    if not len(fa) or not len(fb):
        raise HTTPException(422, "أحد التسجيلين قصير جدًا للمقارنة")
    r = lab.compare_fingerprints(fa, fb)
    s = r["similarity"]
    r["verdict"] = ("التسجيلان من المصدر نفسه على الأرجح" if s >= 0.75 else
                    "تشابه جزئي: ربما مقطع مشترك أو إعادة تسجيل" if s >= 0.62 else "تسجيلان مختلفان")
    r["grade"] = "مؤشر قوي" if s >= 0.75 else "مؤشر" if s >= 0.62 else "لا يكفي"
    return r


SEEN_FETCH_MAX = 30 * 1024 * 1024


@router.post("/seen-before")
def seen_before(file: UploadFile | None = File(None), url: str = Form(""), sha256: str = Form(""), text: str = Form(""),
                user: User = Depends(use), db: Session = Depends(get_db)):
    """«شوهدت من قبل» دون حفظ شيء: ملف (أو بصمته sha256 لملف كبير)، أو رابط صورة (صورة خبر مرصود)، أو نص.
    يعيد {"matches": [...]}: الشائعات التي فيها الملف نفسه أو صورة شبيهة جدًا به دليلًا، أو نص يشبه نص شائعة لها حكم."""
    from marsad.labs import seen

    if text.strip():
        return {"matches": seen.text_seen_before(db, text[:20000]), "kind": "text"}
    h = {"sha256": "", "phash": ""}
    if file is not None:
        raw = file.file.read(SEEN_FETCH_MAX + 1)
        if len(raw) > SEEN_FETCH_MAX:
            raw = b""
        h = seen.hashes_of(raw) if raw else h
        if sha256 and len(sha256) == 64:
            h["sha256"] = sha256.lower()  # الجزء المرسل من ملف كبير لا يعطي بصمته: المتصفح يحسبها
    elif sha256 and len(sha256) == 64 and all(c in "0123456789abcdef" for c in sha256.lower()):
        h["sha256"] = sha256.lower()
    elif url.startswith(("http://", "https://")):
        known = db.scalars(select(MediaFile).where(MediaFile.url == url[:1000], MediaFile.kind != "keyframe")).first()
        if known is not None:
            return {"matches": seen.for_media(db, known), "kind": known.kind, "media_id": known.id}
        ev = db.scalars(select(Evidence).where(Evidence.url == url[:1000], Evidence.sha256 != "")).first()
        if ev is not None:
            h["sha256"] = ev.sha256
        else:
            from marsad.monitor.fetch import FetchError, get

            try:  # الجلب بقواعد الحماية نفسها (لا عناوين داخلية)، بحد 30 ميغابايت، ولا يُحفظ شيء
                r = get(url, check_robots=False, max_bytes=SEEN_FETCH_MAX)
            except FetchError as e:
                raise HTTPException(422, str(e)) from None
            if not r.headers.get("content-type", "").lower().startswith("image/"):
                raise HTTPException(422, "الرابط ليس صورة. افتح الصورة نفسها وانسخ رابطها، أو نزّلها وارفعها.")
            h = seen.hashes_of(r.content)
    else:
        raise HTTPException(422, "ارفع ملفًا أو ضع رابط صورة أو نصًا")
    return {"matches": seen.media_seen_before(db, sha=h["sha256"], phash=h["phash"]), "kind": "image" if h["phash"] else "file"}


class FoundEarlierIn(BaseModel):
    url: str = Field(min_length=8, max_length=1000)
    date: str = Field(min_length=4, max_length=40)
    engine: str = Field(default="", max_length=40)
    note: str = Field(default="", max_length=2000)
    claim_id: int | None = None


def _found_date(s: str) -> datetime:
    import re

    s = s.strip().translate(str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789"))
    m = re.fullmatch(r"(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{4})", s)
    try:
        if m:
            d = datetime(int(m.group(3)), int(m.group(2)), int(m.group(1)))
        else:
            d = datetime.fromisoformat(s.replace("Z", "+00:00")[:19])
    except ValueError:
        raise HTTPException(422, "التاريخ بصيغة يوم/شهر/سنة، مثل 15/3/2024") from None
    if not 1990 <= d.year <= 2100:
        raise HTTPException(422, "تاريخ خارج النطاق. اختر تاريخًا بين سنة 1990 وسنة 2100.")
    from datetime import timezone

    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


@router.post("/media/{mid}/found-earlier")
def found_earlier(mid: int, body: FoundEarlierIn, user: User = Depends(use), db: Session = Depends(get_db)):
    """«وجدتُها منشورة قبل…»: بعد البحث العكسي يلصق الصحفي رابط المنشور الأقدم وتاريخه، فيُحفظ مع الصورة،
    ومع claim_id يُرفق دليلًا بدرجته: أقدم من ظهور الادّعاء ← «مؤشر قوي» (يصبح ثابتًا بحفظ نسخة من الصفحة)."""
    from marsad.monitor.discover import clean_url

    m = _get(db, mid)
    try:
        u = clean_url(body.url)
    except ValueError:
        raise HTTPException(422, "الرابط غير صحيح") from None
    if not u.startswith(("http://", "https://")):
        raise HTTPException(422, "الرابط غير صحيح")
    when = _found_date(body.date)
    entry = {"url": u, "date": when.date().isoformat(), "engine": body.engine.strip()[:40], "note": body.note.strip()[:2000],
             "by": user.id, "at": lab.utcnow().isoformat()}
    m.data = {**(m.data or {}), "found_earlier": [*[x for x in (m.data or {}).get("found_earlier", []) if x.get("url") != u], entry][-20:]}
    out: dict = {"found_earlier": m.data["found_earlier"]}
    if body.claim_id is not None:
        from marsad.rbac.service import effective_permissions

        if "claims.create" not in effective_permissions(user):
            raise HTTPException(403, "لا تملك صلاحية إضافة الأدلة. اطلبها من المدير.")
        c = db.get(Claim, body.claim_id)
        if c is None:
            raise HTTPException(404, "الادّعاء غير موجود")
        claim_at = c.first_seen_at or c.created_at
        if claim_at is not None and claim_at.tzinfo is None:
            from datetime import timezone

            claim_at = claim_at.replace(tzinfo=timezone.utc)
        older = claim_at is not None and when.date() < claim_at.date()
        grade = "مؤشر قوي" if older else "مؤشر"
        d_ar = f"{when.day}/{when.month}/{when.year}"
        text = (f"الصورة منشورة في {d_ar} قبل ظهور الادّعاء" if older else f"الصورة منشورة في {d_ar}، وليس قبل ظهور الادّعاء")
        e = Evidence(claim_id=c.id, kind="check", title=f"وُجدت منشورة من قبل ({body.engine.strip() or 'بحث عكسي'}): {text}"[:400],
                     url=u, sha256=m.sha256, grade=grade, added_by=user.id, is_conclusive=False,
                     note=body.note.strip() or "احفظ نسخة من الصفحة («احفظ الصفحة الآن») لتبقى دليلًا ثابتًا إن حُذفت.",
                     data={"media_id": m.id, "media_kind": m.kind, "image_sha": m.sha256 if m.kind == "image" else "",
                           "found_url": u, "found_date": entry["date"], "engine": entry["engine"], "older": older,
                           "grade_text": GRADE_SHOWN.get(grade, grade)})
        db.add(e)
        db.flush()
        record(db, user, "labs.found_earlier", "claim", c.id, after={"media_id": m.id, "url": u, "date": entry["date"], "grade": grade})
        out.update({"evidence_id": e.id, "claim_id": c.id, "grade": grade, "older": older, "text": text})
    else:
        record(db, user, "labs.found_earlier", "media", m.id, after={"url": u, "date": entry["date"]})
    db.commit()
    return out


class SunIn(BaseModel):
    lat: float
    lon: float
    when: str
    shadow_azimuth: float | None = None
    shadow_ratio: float | None = None


@router.post("/sun")
def sun_calc(body: SunIn, _: User = Depends(use)):
    if not (-90 <= body.lat <= 90 and -180 <= body.lon <= 180):
        raise HTTPException(422, "إحداثيات غير صحيحة")
    return sun.check_shadow(body.lat, body.lon, _parse_when(body.when), body.shadow_azimuth, body.shadow_ratio)


class AttachIn(BaseModel):
    claim_id: int
    note: str = ""


GRADE_SHOWN = {"مؤشر": "مؤشر (لا يكفي وحده للحكم)"}


def _attach(db: Session, user: User, m: MediaFile, c: Claim, note: str = "") -> dict:
    """يضيف نتيجة المختبر دليلًا بدرجتها كما هي: «مؤشر» يبقى مؤشرًا (لا يكفي وحده للحكم)، لا يُخفى في «لا يكفي»."""
    o = lab.overall(m)
    because = "؛ ".join(b["summary"] for b in o["because"])
    when = c.first_seen_at or c.created_at
    cmp = lab.capture_vs(m, when) if m.kind == "image" else None
    gps = next(((k.result or {}).get("gps") for k in m.checks if k.check == "exif"), None) or None
    dup = db.scalars(select(Evidence).where(Evidence.claim_id == c.id, Evidence.sha256 == m.sha256, Evidence.kind == "check")).first()
    if dup is not None:  # الملف نفسه مرفق بالادّعاء من قبل
        return {"evidence_id": dup.id, "grade": dup.grade, "grade_text": GRADE_SHOWN.get(dup.grade, dup.grade), "summary": because,
                "date_check": cmp, "gps": gps, "media_id": m.id, "already": True}
    e = Evidence(claim_id=c.id, kind="check", title=f"فحص {m.filename or lab.KIND_LABEL.get(m.kind, m.kind)}: {because or 'لا نتيجة حاسمة'}"[:400],
                 url=m.url, file_path=m.path, sha256=m.sha256, grade=o["grade"], note=note or (cmp["text"] if cmp else ""),
                 added_by=user.id, is_conclusive=o["grade"] == "قاطع",
                 data={"media_id": m.id, "media_kind": m.kind, "grade_text": GRADE_SHOWN.get(o["grade"], o["grade"]), "date_check": cmp,
                       "gps": gps, "checks": [{"check": k.check, "grade": k.grade, "summary": k.summary} for k in m.checks]})
    db.add(e)
    db.flush()
    record(db, user, "labs.attach", "claim", c.id, after={"media_id": m.id, "grade": e.grade})
    return {"evidence_id": e.id, "grade": e.grade, "grade_text": GRADE_SHOWN.get(e.grade, e.grade), "summary": because,
            "date_check": cmp, "gps": gps, "media_id": m.id, "already": False}


@router.post("/media/{mid}/attach")
def attach(mid: int, body: AttachIn, user: User = Depends(require("labs.use", "claims.create")), db: Session = Depends(get_db)):
    """يضيف نتيجة المختبر دليلًا في بطاقة الادّعاء، بدرجتها كما هي."""
    m = _get(db, mid)
    c = db.get(Claim, body.claim_id)
    if c is None:
        raise HTTPException(404, "الادّعاء غير موجود")
    out = _attach(db, user, m, c, body.note)
    db.commit()
    return out


@router.get("/media/{mid}/report")
def report(mid: int, user: User = Depends(use), db: Session = Depends(get_db)):
    """تقرير التحقق: صفحة للطباعة أو الحفظ PDF من المتصفح. داخلي للفريق، لا يُنشر."""
    from html import escape

    from fastapi.responses import HTMLResponse

    m = _get(db, mid)
    o = lab.overall(m)
    rows = "".join(f"<tr><td>{escape(LABELS.get(c.check, c.check))}</td><td>{escape(_summary(c))}</td><td><b>{escape(c.grade)}</b></td></tr>"
                   for c in m.checks if c.check not in ("hashes",))
    html = f"""<!doctype html><html lang="ar" dir="rtl"><meta charset="utf-8"><title>تقرير تحقق #{m.id}</title>
<style>body{{font-family:system-ui,'Noto Sans Arabic',sans-serif;max-width:820px;margin:24px auto;color:#111;line-height:1.6}}
table{{border-collapse:collapse;width:100%}}td,th{{border:1px solid #ccc;padding:6px 8px;text-align:right;vertical-align:top}}
.g{{font-size:20px;font-weight:700}} .mu{{color:#666;font-size:12px}} @media print{{button{{display:none}}}}</style>
<button onclick="print()">طباعة أو حفظ PDF</button>
<h1>تقرير تحقق — {escape(m.filename or m.kind)}</h1>
<p class="mu">داخلي للفريق · أعدّه {escape(user.full_name or user.email)} · {escape(lab.utcnow().strftime('%Y-%m-%d %H:%M'))} UTC</p>
<p class="g">النتيجة: {escape(o['grade'])}</p>
<p>{escape('؛ '.join(b['summary'] for b in o['because']))}</p>
<p class="mu">لا تُصدر الأداة حكمًا قاطعًا دون دليل قاطع.{'' if m.kind == 'audio' else ' خريطة مواضع التعديل والبيانات الوصفية مؤشرات فقط.'}</p>
<table><tr><th>الفحص</th><th>النتيجة</th><th>الدرجة</th></tr>{rows}</table>
<h3>سلسلة الحفظ</h3><p class="mu">SHA-256: {m.sha256}<br>أول رصد: {m.seen_at.isoformat()}<br>المصدر: {escape(m.url or 'رفع يدوي')}</p>
</html>"""
    return HTMLResponse(html, headers={"Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'"})


LABELS = {"exif": "البيانات الوصفية", "c2pa": "شهادة المصدر داخل الملف", "ela": "خريطة مواضع التعديل المحتملة (مؤشر فقط)", "ocr": "النص في الصورة",
          "archive": "البحث العكسي في الأرشيف", "probe": "بيانات الفيديو", "keyframes": "اللقطات المفتاحية", "splice": "علامات القص واللصق",
          "transcript": "تفريغ الكلام إلى نص", "synthetic": "مؤشر توليد الصوت"}
