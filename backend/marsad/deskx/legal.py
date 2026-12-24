"""سجل المخاطر القانونية لكل شائعة أو تحقيق: الإنذارات والشكاوى ومراجعة المحامي، و«حفظ قانوني».

- «حفظ قانوني» مفتوح على شائعة أو تحقيق: لا يُمحى شيء مرتبط به في مدد الاحتفاظ (البلاغات المرتبطة به تبقى)،
  ولا يُحذف دليل ولا لقطة. يرفعه المحرّر حين يُغلق الأمر.
- الملف المرفق (نسخة الإنذار أو الشكوى) يُحفظ مشفّرًا في مجلد «المخاطر القانونية» ببصمته.
- تذكير لا رأي قانوني، مثل قائمة «قبل النشر».
"""

from __future__ import annotations

import hashlib
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from marsad.audit import record
from marsad.core import naming
from marsad.core.arabic import date_ar
from marsad.db import utcnow
from marsad.models import User
from marsad.models.deskx import LegalRisk
from marsad.text import clean_input

KINDS = {"notice": "إنذار قانوني", "complaint": "شكوى", "review": "مراجعة محامٍ", "note": "ملاحظة قانونية"}
REVIEW = {"": "لم تُطلب", "requested": "طُلبت", "done": "تمت"}
DISCLAIMER = "سجل تذكير وليس رأيًا قانونيًا."
MAX_FILE = 20 * 1024 * 1024


class LegalError(ValueError):
    pass


def held_claim_ids(db: Session) -> set[int]:
    return set(db.scalars(select(LegalRisk.claim_id).where(LegalRisk.hold.is_(True), LegalRisk.status == "open",
                                                           LegalRisk.claim_id.is_not(None))))


def held_case_ids(db: Session) -> set[int]:
    return set(db.scalars(select(LegalRisk.case_id).where(LegalRisk.hold.is_(True), LegalRisk.status == "open",
                                                          LegalRisk.case_id.is_not(None))))


def is_held(db: Session, claim_id: int | None = None, case_id: int | None = None) -> bool:
    q = select(LegalRisk.id).where(LegalRisk.hold.is_(True), LegalRisk.status == "open")
    if claim_id is not None:
        return db.scalar(q.where(LegalRisk.claim_id == claim_id).limit(1)) is not None
    if case_id is not None:
        return db.scalar(q.where(LegalRisk.case_id == case_id).limit(1)) is not None
    return False


def _store(raw: bytes, filename: str, title: str) -> tuple[str, str]:
    from marsad import crypto
    from marsad.core.arabic import is_executable

    if is_executable(raw, filename):
        raise LegalError("هذا ملف برنامج لا وثيقة. أرفق نسخة الإنذار صورةً أو PDF.")
    sha = hashlib.sha256(raw).hexdigest()
    ext = "." + filename.rsplit(".", 1)[-1][:8] if "." in filename else ""
    name = naming.file_name("وثيقة قانونية", title, sha, utcnow(), f"{ext}.enc")
    enc = crypto._fernet().encrypt(raw)
    return naming.save("legal", name=name, raw=enc), sha


def read_file(r: LegalRisk) -> bytes:
    from marsad import crypto
    from marsad.core.paths import data_file

    return crypto._fernet().decrypt(data_file(r.file_path).read_bytes())


def create(db: Session, actor: User, *, claim_id: int | None, case_id: int | None, kind: str, title: str, details: str = "",
           received_at: datetime | None = None, hold: bool = False, review: str = "", raw: bytes | None = None,
           filename: str = "") -> LegalRisk:
    if kind not in KINDS:
        raise LegalError("اختر النوع من القائمة.")
    if review not in REVIEW:
        raise LegalError("حالة المراجعة غير معروفة.")
    t = " ".join(clean_input(title or "").split())[:300] or KINDS[kind]
    r = LegalRisk(claim_id=claim_id, case_id=case_id, kind=kind, title=t, details=clean_input(details or "")[:8000],
                  received_at=received_at, hold=bool(hold), review=review, created_by=actor.id)
    if raw:
        if len(raw) > MAX_FILE:
            raise LegalError("الملف أكبر من 20 ميغابايت.")
        r.file_path, r.sha256 = _store(raw, filename or "وثيقة", t)
        r.file_name = naming.clean(filename or "وثيقة", 200)
    db.add(r)
    db.flush()
    record(db, actor, "legal.add", "claim" if claim_id else "case", str(claim_id or case_id),
           None, {"risk_id": r.id, "kind": kind, "hold": r.hold})
    return r


def update(db: Session, actor: User, r: LegalRisk, *, hold: bool | None = None, review: str | None = None,
           review_note: str | None = None, close: bool | None = None) -> LegalRisk:
    before = {"hold": r.hold, "review": r.review, "status": r.status}
    if hold is not None:
        r.hold = bool(hold)
    if review is not None:
        if review not in REVIEW:
            raise LegalError("حالة المراجعة غير معروفة.")
        r.review = review
    if review_note is not None:
        r.review_note = clean_input(review_note)[:4000]
    if close is not None:
        if close and r.status == "open":
            r.status, r.closed_at, r.closed_by = "closed", utcnow(), actor.id
        elif not close and r.status == "closed":
            r.status, r.closed_at, r.closed_by = "open", None, None
    db.flush()
    record(db, actor, "legal.update", "legal_risk", str(r.id), before, {"hold": r.hold, "review": r.review, "status": r.status})
    return r


def view(db: Session, r: LegalRisk, tz) -> dict:
    u = db.get(User, r.created_by) if r.created_by else None
    return {"id": r.id, "claim_id": r.claim_id, "case_id": r.case_id, "kind": r.kind, "kind_ar": KINDS.get(r.kind, r.kind),
            "title": r.title, "details": r.details, "received": date_ar(r.received_at.astimezone(tz)) if r.received_at else "",
            "has_file": bool(r.file_path), "file_name": r.file_name, "sha8": r.sha256[:8], "review": r.review,
            "review_ar": REVIEW.get(r.review, ""), "review_note": r.review_note, "hold": r.hold, "status": r.status,
            "by": (u.full_name or u.email.split("@")[0]) if u else "", "created": date_ar(r.created_at.astimezone(tz))}


def for_target(db: Session, claim_id: int | None = None, case_id: int | None = None) -> list[LegalRisk]:
    q = select(LegalRisk).order_by(LegalRisk.id.desc())
    q = q.where(LegalRisk.claim_id == claim_id) if claim_id is not None else q.where(LegalRisk.case_id == case_id)
    return list(db.scalars(q))


def register(db: Session) -> list[LegalRisk]:
    """كل ما هو مفتوح (للمحرّر الأول والمحامي)."""
    return list(db.scalars(select(LegalRisk).where(LegalRisk.status == "open").order_by(LegalRisk.id.desc()).limit(300)))


def defamation_review_needed(db: Session, claim_id: int, hint_fired: bool) -> bool:
    """«مراجعة قانونية» اختيارية: تُقترح حين يطلق تنبيه التشهير ولم تُطلب مراجعة بعد."""
    if not hint_fired:
        return False
    return not any(r.review in ("requested", "done") for r in for_target(db, claim_id=claim_id))
