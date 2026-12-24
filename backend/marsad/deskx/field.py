"""«التقط من الميدان»: صورة أو فيديو من هاتف الصحفي في مكان الحدث، ببصمة تُحسب على الهاتف قبل الرفع.

- الموقع (GPS) اختياري، ويُطلب إذن صريح في كل مرة. الوقت وقت الهاتف ووقت الوصول معًا.
- البصمة (SHA-256) تُحسب على الهاتف، ثم يحسبها الخادم من جديد: إن تطابقتا فالملف «مختوم ببصمته» ولم يتغير في الطريق.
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
    meta = {"client_id": cid, "device_sha": dev, "sealed": sealed, "captured_at": when.isoformat() if when else "",
            "received_at": utcnow().isoformat(), "location": loc, "consent": bool(loc)}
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
        e = Evidence(claim_id=c.id, kind="file", title=TITLE, sha256=sha, added_by=user.id, note=(note or "")[:2000],
                     grade="", data={"media_id": m.id, "media_kind": m.kind, "filename": filename[:200], "field": meta,
                                     **({"place": loc} if loc else {})})
        db.add(e)
        if c.status == "new":
            c.status = "investigating"
        db.flush()
        record(db, user, "field.capture", "claim", str(c.id), None, {"evidence_id": e.id, "sealed": sealed, "location": bool(loc)})
        return {"evidence_id": e.id, "claim_id": c.id, "media_id": m.id, "sealed": sealed, "sha256": sha, "duplicate": False}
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
    cases.custody(db, cs, user, "field", d, detail=f"{TITLE}: {'مختومة ببصمتها' if sealed else 'دون بصمة من الهاتف'}"
                  + (f"، الموقع {loc['lat']}, {loc['lon']}" if loc else ""))
    record(db, user, "field.capture", "case", str(cs.id), None, {"document": d.number, "sealed": sealed, "location": bool(loc)})
    return {"case_id": cs.id, "document": d.number, "sealed": sealed, "sha256": sha, "duplicate": False}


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
