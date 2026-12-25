"""«التقط من الميدان»: صورة أو فيديو من هاتف الصحفي في مكان الحدث، ببصمة تُحسب على الهاتف قبل الرفع.

- الموقع (GPS) اختياري، ويُطلب إذن صريح في كل مرة. الوقت وقت الهاتف ووقت الوصول معًا.
- البصمة (SHA-256) تُحسب على الهاتف، ثم يحسبها الخادم من جديد: إن تطابقتا فالملف «لم يتغير في الطريق» (لا أكثر: البصمة
  يحسبها البرنامج نفسه على الهاتف، فلا تثبت متى ولا أين صُوّر).
- وقت الهاتف يُقارن بوقت الوصول، ووقت الصورة وموقعها في EXIF بما أرسله الهاتف: فرق أكثر من 24 ساعة أو 50 كم يُعلَّم،
  و«مشاهدة مباشرة من الصحفي» لا تُكتب إلا إن وصلت اللقطة خلال ثلاث ساعات من التقاطها ولا اختلاف فيها.
- دون اتصال تبقى اللقطة في طابور على الهاتف وتُرفع حين يعود الاتصال؛ رقم اللقطة (client_id) يمنع رفعها مرتين.
- النسخة التي تُنشر للجمهور تُعاد كتابتها دون بيانات EXIF (ومنها الموقع).
"""

from __future__ import annotations

import hashlib
import io
import re
from datetime import datetime

from sqlalchemy.orm import Session

from marsad.audit import record
from marsad.db import utcnow
from marsad.models import User
from marsad.models.claims import Claim, Evidence

TITLE = "مشاهدة مباشرة من الصحفي"
TITLE_LATE = "لقطة رفعها الصحفي"
SEALED_AR = "لم تتغير في الطريق"
LIVE_HOURS = 3
MISMATCH_HOURS = 24
MISMATCH_KM = 50
MAX = 200 * 1024 * 1024
_HEX = re.compile(r"^[0-9a-f]{64}$")


class FieldError(ValueError):
    pass


def _clean_loc(lat, lon, acc) -> dict | None:
    if lat is None or lon is None:
        return None
    try:
        lat, lon = float(lat), float(lon)
    except (TypeError, ValueError):
        return None
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise FieldError("إحداثيات الموقع غير صحيحة.")
    out = {"lat": round(lat, 6), "lon": round(lon, 6)}
    try:
        if acc is not None:
            out["accuracy_m"] = round(float(acc))
    except (TypeError, ValueError):
        pass
    return out


def _exif(raw: bytes) -> dict:
    """وقت التقاط الصورة وموقعها من EXIF إن وُجدا (دون فكّ الصورة كلها)."""
    from PIL import Image

    out: dict = {}
    try:
        with Image.open(io.BytesIO(raw)) as im:
            ex = im.getexif()
            sub = ex.get_ifd(0x8769) if ex else {}
            t = (sub or {}).get(0x9003) or ex.get(0x0132)  # DateTimeOriginal ثم DateTime
            if t:
                try:
                    out["time"] = datetime.strptime(str(t).strip("\x00 "), "%Y:%m:%d %H:%M:%S")
                except ValueError:
                    pass
            gps = ex.get_ifd(0x8825) if ex else {}
            if gps and 2 in gps and 4 in gps:
                def deg(v):
                    d, m, s_ = (float(x) for x in v)
                    return d + m / 60 + s_ / 3600
                lat, lon = deg(gps[2]), deg(gps[4])
                if gps.get(1) in ("S", b"S"):
                    lat = -lat
                if gps.get(3) in ("W", b"W"):
                    lon = -lon
                out["lat"], out["lon"] = round(lat, 5), round(lon, 5)
    except Exception:  # noqa: BLE001 — ملف ليس صورة أو EXIF تالف: لا مقارنة
        return {}
    return out


def _km(a: dict, b: dict) -> float:
    from math import asin, cos, radians, sin, sqrt

    la1, lo1, la2, lo2 = map(radians, (a["lat"], a["lon"], b["lat"], b["lon"]))
    h = sin((la2 - la1) / 2) ** 2 + cos(la1) * cos(la2) * sin((lo2 - lo1) / 2) ** 2
    return 2 * 6371 * asin(sqrt(h))


def checks(when: datetime | None, received: datetime, loc: dict | None, raw: bytes) -> list[str]:
    """ما يستحق التنبيه في اللقطة: وقت الهاتف بعيد عن وقت الوصول، أو EXIF يخالف الوقت أو الموقع."""
    from datetime import timezone

    flags = []
    if when is not None:
        w = when if when.tzinfo else when.replace(tzinfo=timezone.utc)
        gap = (received - w).total_seconds() / 3600
        if gap > MISMATCH_HOURS:
            flags.append(f"وقت الهاتف يسبق وقت الوصول بـ{round(gap)} ساعة (أكثر من 24 ساعة)")
        elif gap < -0.25:
            flags.append("وقت الهاتف بعد وقت الوصول: ساعة الهاتف غير مضبوطة")
    ex = _exif(raw) if raw[:3] == b"\xff\xd8\xff" or raw[:4] in (b"II*\x00", b"MM\x00*") else {}
    if ex.get("time") and when is not None:
        w = when.replace(tzinfo=None) if when.tzinfo is None else when.astimezone(timezone.utc).replace(tzinfo=None)
        if abs((ex["time"] - w).total_seconds()) / 3600 > MISMATCH_HOURS + 3:  # EXIF بالتوقيت المحلي غالبًا
            flags.append(f"وقت الصورة في بياناتها ({ex['time']:%d/%m/%Y}) يختلف عن الوقت المرسل")
    if "lat" in ex and loc:
        d = _km(ex, loc)
        if d > MISMATCH_KM:
            flags.append(f"موقع الصورة في بياناتها يبعد نحو {round(d)} كم عن الموقع المرسل")
    return flags


def capture(db: Session, user: User, raw: bytes, filename: str, *, claim_id: int | None, case_id: int | None,
            device_sha: str = "", captured_at: str = "", lat=None, lon=None, accuracy=None, client_id: str = "",
            note: str = "") -> dict:
    if not raw:
        raise FieldError("الملف فارغ.")
    if len(raw) > MAX:
        raise FieldError("الملف أكبر من 200 ميغابايت. قصّ الفيديو إلى الجزء المهم.")
    if bool(claim_id) == bool(case_id):
        raise FieldError("اختر شائعة أو تحقيقًا واحدًا تُرفق به اللقطة.")
    sha = hashlib.sha256(raw).hexdigest()
    dev = (device_sha or "").strip().lower()
    if dev and not _HEX.match(dev):
        dev = ""
    sealed = bool(dev) and dev == sha
    cid = re.sub(r"[^A-Za-z0-9_-]", "", client_id or "")[:64]
    when = None
    if captured_at:
        try:
            when = datetime.fromisoformat(captured_at.replace("Z", "+00:00"))
        except ValueError:
            when = None
    loc = _clean_loc(lat, lon, accuracy)
    now = utcnow()
    flags = checks(when, now, loc, raw)
    live = when is not None and not flags and (now - (when if when.tzinfo else when.replace(tzinfo=now.tzinfo))).total_seconds() <= LIVE_HOURS * 3600
    title = TITLE if live else TITLE_LATE
    meta = {"client_id": cid, "device_sha": dev, "sealed": sealed, "sealed_ar": SEALED_AR if sealed else "", "captured_at": when.isoformat() if when else "",
            "received_at": now.isoformat(), "location": loc, "consent": bool(loc), "live": live, "flags": flags}
    if claim_id:
        c = db.get(Claim, claim_id)
        if c is None:
            raise FieldError("الشائعة غير موجودة.")
        if cid:
            for e in c.evidence:
                if ((e.data or {}).get("field") or {}).get("client_id") == cid:
                    return {"evidence_id": e.id, "claim_id": c.id, "sealed": e.data["field"].get("sealed", False), "sha256": e.sha256, "duplicate": True}
        from marsad.labs import media as lab

        try:
            m = lab.ingest(db, raw, filename or "field.jpg", origin="field", user_id=user.id, seen_at=when, run=True)
        except lab.LabError as x:
            raise FieldError(str(x)) from None
        e = Evidence(claim_id=c.id, kind="file", title=title, sha256=sha, added_by=user.id, note=(note or "")[:2000],
                     grade="", data={"media_id": m.id, "media_kind": m.kind, "filename": filename[:200], "field": meta,
                                     **({"place": loc} if loc else {})})
        db.add(e)
        if c.status == "new":
            c.status = "investigating"
        db.flush()
        record(db, user, "field.capture", "claim", str(c.id), None, {"evidence_id": e.id, "sealed": sealed, "location": bool(loc)})
        if flags:
            record(db, user, "field.time_mismatch", "claim", str(c.id), None, {"evidence_id": e.id, "flags": flags})
        return {"evidence_id": e.id, "claim_id": c.id, "media_id": m.id, "sealed": sealed, "sha256": sha, "duplicate": False,
                "live": live, "flags": flags, "title": title}
    from marsad.cases import core as cases
    from marsad.models.cases import Case

    try:
        cs = cases.require_access(db, db.get(Case, case_id), user, "edit")
    except cases.CaseError as x:
        raise FieldError(str(x)) from None
    try:
        d = cases.add_document(db, cs, user, raw, filename or "field.jpg")
    except cases.CaseError as x:
        if "نفسها موجودة" in str(x):
            return {"case_id": cs.id, "sealed": sealed, "sha256": sha, "duplicate": True}
        raise FieldError(str(x)) from None
    cases.custody(db, cs, user, "field", d, detail=f"{title}: {SEALED_AR if sealed else 'دون بصمة من الهاتف'}"
                  + (f"، الموقع {loc['lat']}, {loc['lon']}" if loc else "") + ("؛ تنبيه: " + "؛ ".join(flags) if flags else ""))
    record(db, user, "field.capture", "case", str(cs.id), None, {"document": d.number, "sealed": sealed, "location": bool(loc)})
    if flags:
        record(db, user, "field.time_mismatch", "case", str(cs.id), None, {"document": d.number, "flags": flags})
    return {"case_id": cs.id, "document": d.number, "sealed": sealed, "sha256": sha, "duplicate": False, "live": live, "flags": flags,
            "title": title}


def _round(loc: dict | None, nd: int) -> dict | None:
    if not loc or "lat" not in loc:
        return loc
    return {"lat": round(float(loc["lat"]), nd), "lon": round(float(loc["lon"]), nd), "coarse": True,
            "accuracy_note": "موقع تقريبي (نحو 10 كم)" if nd <= 1 else "موقع تقريبي (نحو كيلومتر)"}


def coarse_data(d: dict) -> dict:
    """بيانات اللقطة بموقع تقريبي (منزلة عشرية واحدة ≈ 10 كم): لمن ليس محرّرًا ولا صاحب اللقطة."""
    out = dict(d)
    if out.get("place"):
        out["place"] = _round(out["place"], 1)
    if isinstance(out.get("field"), dict) and out["field"].get("location"):
        out["field"] = {**out["field"], "location": _round(out["field"]["location"], 1)}
    return out


COARSEN_DAYS = 30


def coarsen_old(db: Session, now: datetime | None = None, limit: int = 500) -> int:
    """بعد 30 يومًا يصير موقع الصحفي في اللقطات الميدانية تقريبيًا (نحو كيلومتر) في القاعدة نفسها."""
    from datetime import timedelta

    from sqlalchemy import select

    now = now or utcnow()
    n = 0
    for e in db.scalars(select(Evidence).where(Evidence.title.in_((TITLE, TITLE_LATE)), Evidence.added_at < now - timedelta(days=COARSEN_DAYS))
                        .limit(limit * 4)):
        d = e.data or {}
        f = d.get("field") or {}
        if not d.get("place") and not f.get("location"):
            continue
        if (d.get("place") or {}).get("coarse") and (f.get("location") or {}).get("coarse", True):
            continue
        nd = dict(d)
        if nd.get("place"):
            nd["place"] = _round(nd["place"], 2)
        if f.get("location"):
            nd["field"] = {**f, "location": _round(f["location"], 2)}
        e.data = nd
        n += 1
        if n >= limit:
            break
    return n


def public_copy(raw: bytes) -> bytes:
    """نسخة للنشر دون EXIF (الموقع ونوع الهاتف والوقت): تُعاد كتابة الصورة من بكسلاتها."""
    from PIL import Image, ImageOps

    with Image.open(io.BytesIO(raw)) as src:
        orig = (src.format or "").upper()
        im = ImageOps.exif_transpose(src)
        clean = Image.new(im.mode, im.size)
        clean.putdata(list(im.getdata()))
        out = io.BytesIO()
        fmt = "PNG" if orig == "PNG" or im.mode in ("RGBA", "LA", "P") else "JPEG"
        if fmt == "JPEG" and clean.mode not in ("RGB", "L"):
            clean = clean.convert("RGB")
        clean.save(out, fmt, **({"quality": 92} if fmt == "JPEG" else {}))
        return out.getvalue()
