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


from marsad import estimates  # noqa: E402


def view(m: MediaFile, user: User | None = None) -> dict:
    return {"case_id": m.case_id, "confidential_seen": _conf_seen(m, user), "id": m.id, "kind": m.kind, "mime": m.mime, "filename": m.filename, "size": m.size, "sha256": m.sha256,
            "phash": m.phash, "width": m.width, "height": m.height, "duration": m.duration, "origin": m.origin, "url": m.url,
            "seen_at": m.seen_at.isoformat(), "overall": lab.overall(m),
            "checks": [{"id": c.id, "check": c.check, "label": LABELS.get(c.check, c.check), "grade": c.grade, "summary": _summary(c), "result": c.result,
                        "estimate": estimates.for_check(c.check, c.result), "no_estimate_why": estimates.no_estimate_why(c.check)}
                       for c in m.checks],
            "reverse_links": lab.reverse_search_links(m.url), "reused": bool(getattr(m, "reused", False)),
            "seen_before": _travel_seen(m, user), "found_earlier": (m.data or {}).get("found_earlier", [])}


def _travel_seen(m: MediaFile, user: User | None) -> list[dict]:
    """«شوهدت من قبل» دون ما يخفيه «القفل السريع» عن صاحبه (r3 #3)."""
    rows = _seen(m)
    if not rows or user is None:
        return rows
    from sqlalchemy.orm import object_session

    from marsad.claims import sensitivity

    db = object_session(m)
    hide = sensitivity.travel_filter_ids(db, user, [r.get("claim_id") for r in rows]) if db is not None else set()
    return [r for r in rows if r.get("claim_id") not in hide]


def _conf_seen(m: MediaFile, user: User | None) -> str:
    """الملف نفسه رُفع لتحقيق سري لا يعمل عليه المستخدم: يُقال ذلك فقط، دون أي تفصيل (r2 I9)."""
    from sqlalchemy.orm import object_session

    db = object_session(m)
    if db is None:
        return ""
    mine = my_cases(db, user)
    q = select(MediaFile.case_id).where(MediaFile.id != m.id, MediaFile.case_id.is_not(None), MediaFile.sha256 == m.sha256)
    others = {x for x in db.scalars(q) if x not in mine}
    return "شوهدت في مادة سرية لتحقيق لا تعمل عليه." if others else ""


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


def case_of(db: Session, m: MediaFile) -> int | None:
    """التحقيق السري الذي رُفعت له المادة (أو لأصلها، للقطات الفيديو)."""
    if m.case_id:
        return m.case_id
    if m.parent_id:
        p = db.get(MediaFile, m.parent_id)
        return p.case_id if p is not None else None
    return None


def my_cases(db: Session, user: User | None) -> set[int]:
    from marsad.models.cases import CaseMember

    if user is None:
        return set()
    return set(db.scalars(select(CaseMember.case_id).where(CaseMember.user_id == user.id)))


def can_see(db: Session, m: MediaFile, user: User | None) -> bool:
    """مادة رُفعت لتحقيق سري: لفريق التحقيق وحده، ولو كان المستخدم مديرًا (r2 I9)."""
    cid = case_of(db, m)
    return cid is None or cid in my_cases(db, user)


def _get(db: Session, mid: int, user: User | None = None) -> MediaFile:
    m = db.get(MediaFile, mid)
    if m is None or m.kind == "keyframe" or not can_see(db, m, user):
        raise HTTPException(404, "غير موجود")
    return m


URL_MAX = 200 * 1024 * 1024  # ملف يُنزَّل من رابط لفحصه (أكبر من هذا يُنزَّل يدويًا ثم يُرفع)


@router.post("/media")
def upload(file: UploadFile | None = File(None), url: str = Form(""), claimed_at: str = Form(""), claim_id: int | None = Form(None),
                 note: str = Form(""), case_id: int | None = Form(None), user: User = Depends(use), db: Session = Depends(get_db)):
    """يفحص ملفًا. مع claim_id (من بطاقة الشائعة): يُقارن بتاريخ ظهور الشائعة ويُرفق دليلًا في الخطوة نفسها.
    مع case_id (من صفحة تحقيق): المادة لفريق التحقيق وحده، لا تظهر في «آخر الفحوص» لغيرهم."""
    claimed = _parse_when(claimed_at)
    if case_id is not None:
        from marsad.cases import core as cases_core
        from marsad.models.cases import Case

        try:
            cases_core.require_access(db, db.get(Case, case_id), user, "edit")
        except cases_core.CaseError as e:
            raise HTTPException(e.status, str(e)) from None
    claim = None
    if claim_id is not None:
        from marsad.rbac.service import effective_permissions

        if "claims.create" not in effective_permissions(user):
            raise HTTPException(403, "لا تملك صلاحية إضافة الأدلة. اطلبها من المدير.")
        claim = db.get(Claim, claim_id)
        if claim is None:
            raise HTTPException(404, "الشائعة غير موجودة")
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
    if case_id is not None and m.case_id is None and not m.reused:
        m.case_id = case_id  # مادة جديدة رُفعت لتحقيق: سرية لفريقه
    elif not can_see(db, m, user):
        raise HTTPException(422, "هذا الملف نفسه محفوظ في مادة سرية لتحقيق لا تعمل عليه.")
    record(db, user, "labs.check", "media", m.id, after={"sha256": m.sha256, "kind": m.kind, "reused": m.reused,
                                                         **({"case": True} if m.case_id else {})})
    out = view(m, user)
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
    return view(m, user)


@router.get("/media")
def recent(kind: str | None = None, limit: int = 30, case_id: int | None = None, user: User = Depends(use), db: Session = Depends(get_db)):
    mine = my_cases(db, user)
    stmt = select(MediaFile).where(MediaFile.kind != "keyframe").order_by(MediaFile.id.desc()).limit(max(1, min(limit, 100)))
    stmt = stmt.where(MediaFile.case_id.is_(None) | MediaFile.case_id.in_(mine or {-1}))  # السري لفريق تحقيقه وحده
    if case_id is not None:
        stmt = stmt.where(MediaFile.case_id == case_id)
    if kind:
        stmt = stmt.where(MediaFile.kind == kind)
    return [{"id": m.id, "kind": m.kind, "filename": m.filename, "seen_at": m.seen_at.isoformat(), "grade": lab.overall(m)["grade"]}
            for m in db.scalars(stmt)]


@router.get("/media/{mid}")
def one(mid: int, user: User = Depends(use), db: Session = Depends(get_db)):
    return view(_get(db, mid, user), user)


@router.post("/media/{mid}/recheck")
def recheck(mid: int, claimed_at: str = Form(""), user: User = Depends(use), db: Session = Depends(get_db)):
    m = _get(db, mid, user)
    lab.analyze(db, m, _parse_when(claimed_at))
    db.commit()
    return view(m, user)


@router.get("/files/{sha}")
def raw_file(sha: str, user: User = Depends(use), db: Session = Depends(get_db)):
    """ملف من الأرشيف (الأصل، أو لقطة، أو خريطة تحليل الضغط) ببصمته."""
    if len(sha) != 64 or not all(c in "0123456789abcdef" for c in sha):
        raise HTTPException(404, "غير موجود")
    from marsad.models.labs import MediaFile

    rows = db.scalars(select(MediaFile).where(MediaFile.sha256 == sha)).all()
    m = next((x for x in rows if can_see(db, x, user)), None)
    if rows and m is None:
        raise HTTPException(404, "غير موجود")  # مادة سرية لتحقيق آخر
    hits = [lab.abs_path(m)] if m and lab.abs_path(m).exists() else []
    if not hits:  # ملف مشتق داخلي (خريطة تحليل، لقطة) محفوظ ببصمته
        root = ensure_storage().archive / "media" / sha[:2]
        hits = list(root.glob(f"{sha}.*")) if root.exists() else []
    if not hits:
        raise HTTPException(404, "غير موجود")
    return FileResponse(hits[0], headers={"X-Content-Type-Options": "nosniff", "Content-Security-Policy": "default-src 'none'"})


@router.post("/audio/compare")
def compare(a: int = Form(...), b: int = Form(...), user: User = Depends(use), db: Session = Depends(get_db)):
    ma, mb = _get(db, a, user), _get(db, b, user)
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
    ومع claim_id يُرفق دليلًا بدرجته: أقدم من ظهور الشائعة ← «مؤشر قوي» (يصبح ثابتًا بحفظ نسخة من الصفحة)."""
    from marsad.monitor.discover import clean_url

    m = _get(db, mid, user)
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
            raise HTTPException(404, "الشائعة غير موجودة")
        claim_at = c.first_seen_at or c.created_at
        if claim_at is not None and claim_at.tzinfo is None:
            from datetime import timezone

            claim_at = claim_at.replace(tzinfo=timezone.utc)
        older = claim_at is not None and when.date() < claim_at.date()
        grade = "مؤشر قوي" if older else "مؤشر"
        d_ar = f"{when.day}/{when.month}/{when.year}"
        text = (f"الصورة منشورة في {d_ar} قبل ظهور الشائعة" if older else f"الصورة منشورة في {d_ar}، وليس قبل ظهور الشائعة")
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
    if dup is not None:  # الملف نفسه مرفق بالشائعة من قبل
        return {"evidence_id": dup.id, "grade": dup.grade, "grade_text": GRADE_SHOWN.get(dup.grade, dup.grade), "summary": because,
                "date_check": cmp, "gps": gps, "media_id": m.id, "already": True}
    # العنوان قصير «فحص photo.jpg — مؤشر»، والملخص الطويل (البيانات الوصفية، C2PA، ELA، الأرشيف) في «التفاصيل» (r1 #17)
    name = m.filename or lab.KIND_LABEL.get(m.kind, m.kind)
    summary = because or "لا نتيجة حاسمة"
    e = Evidence(claim_id=c.id, kind="check", title=f"فحص {name} — {GRADE_SHOWN.get(o['grade'], o['grade']) or 'لا نتيجة حاسمة'}"[:400],
                 url=m.url, file_path=m.path, sha256=m.sha256, grade=o["grade"],
                 note=note or "\n".join(x for x in (summary, cmp["text"] if cmp else "") if x),
                 added_by=user.id, is_conclusive=o["grade"] == "قاطع",
                 data={"media_id": m.id, "media_kind": m.kind, "grade_text": GRADE_SHOWN.get(o["grade"], o["grade"]), "date_check": cmp,
                       "gps": gps, "checks": [{"check": k.check, "grade": k.grade, "summary": k.summary} for k in m.checks]})
    db.add(e)
    db.flush()
    record(db, user, "labs.attach", "claim", c.id, after={"media_id": m.id, "grade": e.grade})
    from marsad.share import _note_seen

    _note_seen(db, c, m)  # «شوهدت من قبل» على البطاقة نفسها حين يُرفق من داخلها (لا من «أرسل إلى المرصد» وحده)
    seen_hits = [h for h in (c.meta or {}).get("seen_before_media", []) if h.get("claim_id") != c.id]
    return {"evidence_id": e.id, "grade": e.grade, "grade_text": GRADE_SHOWN.get(e.grade, e.grade), "summary": because,
            "date_check": cmp, "gps": gps, "media_id": m.id, "already": False, "seen_before": seen_hits}


@router.post("/media/{mid}/attach")
def attach(mid: int, body: AttachIn, user: User = Depends(require("labs.use", "claims.create")), db: Session = Depends(get_db)):
    """يضيف نتيجة المختبر دليلًا في بطاقة الشائعة، بدرجتها كما هي."""
    m = _get(db, mid, user)
    c = db.get(Claim, body.claim_id)
    if c is None:
        raise HTTPException(404, "الشائعة غير موجودة")
    out = _attach(db, user, m, c, body.note)
    db.commit()
    return out


@router.get("/media/{mid}/report")
def report(mid: int, user: User = Depends(use), db: Session = Depends(get_db)):
    """تقرير التحقق: صفحة للطباعة أو الحفظ PDF من المتصفح. داخلي للفريق، لا يُنشر."""
    from html import escape

    from fastapi.responses import HTMLResponse

    m = _get(db, mid, user)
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


# ---------- أدوات المختبر الاختيارية (مطفأة افتراضيًا، يفعّلها المدير) ----------

from marsad.api.tools import any_of  # noqa: E402
from marsad.labs import extras  # noqa: E402

admin_only = require("system.manage")
ARCHIVE = any_of("monitor.view", "claims.create", "cases.create")


def _extra(fn, *a):
    try:
        return fn(*a)
    except extras.ExtraError as e:
        raise HTTPException(422, str(e)) from None


@router.get("/tools")
def tools_info(_: User = Depends(use), db: Session = Depends(get_db)):
    """ما المفعّل من الأدوات الاختيارية (دون مفاتيح)."""
    return extras.public_settings(db)


@router.put("/tools")
def tools_save(body: dict, user: User = Depends(admin_only), db: Session = Depends(get_db)):
    r = _extra(extras.save_settings, db, user, body)
    record(db, user, "labs.tools", "settings", "labs.tools",
           after={k: v for k, v in r.items() if k != "detectors"} | {"detectors": [d["name"] for d in r["detectors"]]})
    db.commit()
    return r


@router.get("/c2pa/trust")
def c2pa_trust(_: User = Depends(admin_only), db: Session = Depends(get_db)):
    return extras.trust_list(db)


class PemIn(BaseModel):
    pem: str = Field(min_length=20, max_length=200_000)


@router.post("/c2pa/trust")
def c2pa_trust_add(body: PemIn, user: User = Depends(admin_only), db: Session = Depends(get_db)):
    r = _extra(extras.trust_add, db, user, body.pem)
    record(db, user, "labs.c2pa_trust_add", "settings", "c2pa.trust")
    db.commit()
    return r


@router.delete("/c2pa/trust/{fp}")
def c2pa_trust_remove(fp: str, user: User = Depends(admin_only), db: Session = Depends(get_db)):
    r = extras.trust_remove(db, user, fp[:64])
    record(db, user, "labs.c2pa_trust_remove", "settings", fp[:64])
    db.commit()
    return r


@router.post("/c2pa/trust/{fp}/restore")
def c2pa_trust_restore(fp: str, user: User = Depends(admin_only), db: Session = Depends(get_db)):
    r = extras.trust_restore(db, user, fp[:64])
    db.commit()
    return r


@router.post("/c2pa/trust-update")
def c2pa_trust_update(user: User = Depends(admin_only), db: Session = Depends(get_db)):
    r = _extra(extras.trust_update, db, user)
    record(db, user, "labs.c2pa_trust_update", "settings", "c2pa.trust", after={"active": r["active"]})
    db.commit()
    return r


class FetchIn(BaseModel):
    url: str = Field(min_length=8, max_length=1000)
    claim_id: int | None = None


@router.post("/media/fetch")
def media_fetch(body: FetchIn, user: User = Depends(use), db: Session = Depends(get_db)):
    """«اجلب الفيديو من الرابط»: منشور فيديو على منصة ← ملف في المختبر ولقطاته. مطفأ ما لم يفعّله المدير.
    تنزيل محتوى المنصات قد تقيّده شروطها: للتحقق الصحفي فقط، ويبقى الملف في أرشيف المرصد."""
    work = extras.tmpdir()
    try:
        path = _extra(extras.fetch_video, db, body.url.strip(), work)
        claim = db.get(Claim, body.claim_id) if body.claim_id else None
        try:
            m = lab.ingest(db, path=path, filename=path.name, origin="url", url=body.url.strip()[:1000], user_id=user.id, run=False)
            lab.analyze(db, m, claim.first_seen_at if claim else None)
        except lab.LabError as e:
            db.rollback()
            raise HTTPException(422, str(e)) from None
    finally:
        import shutil

        shutil.rmtree(work, ignore_errors=True)
    record(db, user, "labs.fetch", "media", m.id, after={"url": body.url[:300], "sha256": m.sha256})
    out = view(m, user)
    if claim is not None:
        from marsad.rbac.service import effective_permissions

        if "claims.create" in effective_permissions(user):
            out["attached"] = _attach(db, user, m, claim, "جُلب من رابط المنشور")
    db.commit()
    return out


@router.post("/media/{mid}/ai-detect")
def ai_detect(mid: int, user: User = Depends(use), db: Session = Depends(get_db)):
    """يرسل الصورة إلى كواشف التوليد التي أضافها المدير، بضغطة من الصحفي. كل نتيجة «مؤشر»، والخلاف يُعرض."""
    m = _get(db, mid, user)
    if m.kind != "image":
        raise HTTPException(422, "كاشف التوليد للصور فقط")
    r = _extra(extras.run_detectors, db, lab.abs_path(m), m.mime)
    for c in [c for c in m.checks if c.check == "ai_detect"]:
        m.checks.remove(c)
    names = "، ".join(f"{x['name']}: {round(x['score'] * 100)}%" for x in r["results"] if x["score"] is not None)
    lab._add(db, m, "ai_detect", "مؤشر" if any(x["score"] is not None for x in r["results"]) else "—",
             ("المحركات مختلفة: " if r["disagree"] else "احتمال التوليد حسب الكاشف: ") + (names or "لا نتيجة"), r)
    record(db, user, "labs.ai_detect", "media", m.id, after={"engines": [x["name"] for x in r["results"]], "disagree": r["disagree"]})
    db.commit()
    return view(m, user)


class StampIn(BaseModel):
    kind: str = Field(pattern="^(snapshot|media)$")
    id: int


@router.post("/stamp")
def stamp(body: StampIn, user: User = Depends(ARCHIVE), db: Session = Depends(get_db)):
    """ختم زمني موثوق (RFC 3161) لبصمة نسخة صفحة أو ملف في المختبر، من الجهة التي وضعها المدير."""
    from marsad.models.tools import Snapshot

    if body.kind == "snapshot":
        s = db.get(Snapshot, body.id)
        if s is None or not s.sha256:
            raise HTTPException(404, "غير موجود")
        if s.case_id:
            from marsad.api.cases import _case

            _case(db, s.case_id, user)
        sha = s.sha256
    else:
        sha = _get(db, body.id, user).sha256
    st = _extra(extras.stamp, db, user, body.kind, body.id, sha)
    record(db, user, "labs.stamp", body.kind, body.id, after={"sha256": sha, "tsa": st.tsa_url})
    db.commit()
    return extras.stamp_view(st)


@router.get("/stamps")
def stamps(kind: str, ids: str = "", _: User = Depends(ARCHIVE), db: Session = Depends(get_db)):
    from marsad.models.labs import TrustedStamp

    want = [int(x) for x in ids.split(",") if x.strip().isdigit()][:200]
    if not want:
        return {"stamps": []}
    rows = db.scalars(select(TrustedStamp).where(TrustedStamp.kind == kind[:12], TrustedStamp.ref_id.in_(want))
                      .order_by(TrustedStamp.id)).all()
    return {"stamps": [extras.stamp_view(s) for s in rows]}


@router.get("/stamps/{stid}/token")
def stamp_token(stid: int, _: User = Depends(ARCHIVE), db: Session = Depends(get_db)):
    from marsad.models.labs import TrustedStamp

    s = db.get(TrustedStamp, stid)
    if s is None or not s.token_path or not data_file(s.token_path).exists():
        raise HTTPException(404, "غير موجود")
    p = data_file(s.token_path)
    return FileResponse(p, media_type="application/timestamp-reply", filename=p.name, content_disposition_type="attachment")


@router.get("/snapshots/{sid}/wacz")
def snapshot_wacz(sid: int, user: User = Depends(ARCHIVE), db: Session = Depends(get_db)):
    """نسخة الصفحة المؤرشفة حزمة WACZ (تُفتح في ReplayWeb.page)، باسمها الموحَّد."""
    from fastapi.responses import Response

    from marsad.core import naming
    from marsad.models.tools import Snapshot

    s = db.get(Snapshot, sid)
    if s is None or not s.html_path:
        raise HTTPException(404, "غير موجود")
    if s.case_id:
        from marsad.api.cases import _case

        _case(db, s.case_id, user)
    p = data_file(s.html_path)
    if not p.exists():
        raise HTTPException(404, "غير موجود")
    raw = extras.wacz(s, p.read_bytes(), s.title)
    name = naming.file_name("نسخة صفحة WACZ", s.title or s.url, s.sha256, s.created_at, ".wacz")
    record(db, user, "labs.wacz", "snapshot", s.id)
    db.commit()
    return Response(raw, media_type="application/wacz", headers=naming.attachment(name))
