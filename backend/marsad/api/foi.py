"""متتبّع طلبات الحصول على المعلومات."""

from __future__ import annotations

import hashlib
from datetime import datetime
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, File, HTTPException, Response, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from marsad.api.deps import read_upload, require
from marsad.audit import record
from marsad.core import naming
from marsad.core.paths import data_file
from marsad.db import get_db, utcnow
from marsad.desk import foi as svc
from marsad.models import User
from marsad.models.desk import InfoRequest
from marsad.rbac.service import set_setting

router = APIRouter(prefix="/api/foi", tags=["foi"])
use = require("foi.use")
ATTACH_LIMIT = 50 * 1024 * 1024
MAX_ATTACHMENTS = 30


def _names(db: Session, rows: list[InfoRequest]) -> dict[int, str]:
    ids = {r.owner_id for r in rows if r.owner_id} | {h.get("by") for r in rows for h in (r.history or []) if h.get("by")}
    if not ids:
        return {}
    return {u.id: u.full_name or u.email.split("@")[0] for u in db.scalars(select(User).where(User.id.in_(ids)))}


def _get(db: Session, user: User, rid: int) -> InfoRequest:
    r = db.get(InfoRequest, rid)
    if r is None or not svc.can_view(user, r):
        raise HTTPException(404, "هذا الطلب غير موجود.")
    return r


def _date(s: str | None, what: str) -> datetime | None:
    if not s:
        return None
    try:
        d = datetime.fromisoformat(s)
        if not 1900 <= d.year <= 2100:
            raise ValueError
    except ValueError:
        raise HTTPException(422, f"{what} غير صحيح. اختره من التقويم.") from None
    return d if d.tzinfo else d.replace(tzinfo=ZoneInfo("Asia/Amman"))


@router.get("/meta")
def meta(_: User = Depends(use), db: Session = Depends(get_db)):
    return {"statuses": svc.STATUSES, "settings": svc.settings(db)}


class SettingsIn(BaseModel):
    deadline_days: int = 30
    remind_days: int = 5


@router.put("/settings")
def put_settings(body: SettingsIn, user: User = Depends(require("system.manage")), db: Session = Depends(get_db)):
    try:
        d = svc.check_days(body.deadline_days)
    except svc.FoiError as e:
        raise HTTPException(422, str(e)) from None
    if not 1 <= body.remind_days <= 60:
        raise HTTPException(422, "التذكير قبل الموعد من يوم إلى 60 يومًا.")
    set_setting(db, svc.SETTINGS_KEY, {"deadline_days": d, "remind_days": body.remind_days}, user)
    db.commit()
    return svc.settings(db)


@router.get("")
def listing(response: Response, status: str = "", q: str = "", limit: int = 500, offset: int = 0,
            user: User = Depends(use), db: Session = Depends(get_db)):
    rows = list(db.scalars(select(InfoRequest).where(svc.visible_clause(user)).order_by(InfoRequest.due_at)))
    now = utcnow()
    names = _names(db, rows)
    out = [svc.view(r, names, now, user.id) for r in rows]
    counts: dict[str, int] = {}
    for v in out:
        counts[v["status"]] = counts.get(v["status"], 0) + 1
    if status:
        out = [v for v in out if v["status"] == status]
    if q.strip():
        from marsad.text import normalize_ar

        w = normalize_ar(q)
        out = [v for v in out if w in normalize_ar(f"{v['authority']} {v['subject']} {v['reference']} {v['details']}")]
    total = len(out)
    limit, offset = max(1, min(limit, 2000)), max(0, offset)
    response.headers["X-Total-Count"] = str(total)
    return {"requests": out[offset:offset + limit], "total": total, "counts": counts, "statuses": svc.STATUSES}


class RequestIn(BaseModel):
    authority: str = ""
    subject: str = ""
    details: str = ""
    reference: str = ""
    submitted_at: str | None = None
    deadline_days: int | None = None
    shared: bool = False
    case_id: int | None = None


def _check_case(db: Session, user: User, case_id: int | None) -> None:
    """ربط الطلب بقضية: لعضو فيها يملك التعديل فقط (القضايا سرية ولا يُكشف وجودها)."""
    if case_id is None:
        return
    from marsad.cases import core as cases_core
    from marsad.models.cases import Case

    try:
        cases_core.require_access(db, db.get(Case, case_id), user, "edit")
    except cases_core.CaseError as e:
        raise HTTPException(403 if e.status == 403 else 404,
                            "لا يمكن ربط الطلب بهذه القضية: إما غير موجودة أو لست عضوًا فيها بصلاحية التعديل.") from None


def _apply(db: Session, r: InfoRequest, body: RequestIn) -> None:
    from marsad.text import clean_input

    authority, subject = clean_input(body.authority)[:300], clean_input(body.subject)[:500]
    if not authority:
        raise HTTPException(422, "اكتب الجهة التي قُدّم إليها الطلب.")
    if not subject:
        raise HTTPException(422, "اكتب موضوع الطلب.")
    sub = _date(body.submitted_at, "تاريخ التقديم") or r.submitted_at or utcnow()
    if svc.aware(sub) > utcnow():
        raise HTTPException(422, "تاريخ التقديم في المستقبل. اختر تاريخ اليوم أو ما قبله.")
    try:
        days = svc.check_days(body.deadline_days if body.deadline_days is not None else (r.deadline_days or svc.settings(db)["deadline_days"]))
    except svc.FoiError as e:
        raise HTTPException(422, str(e)) from None
    r.authority, r.subject = authority, subject
    r.details, r.reference = clean_input(body.details, multiline=True)[:10000], clean_input(body.reference)[:120]
    r.submitted_at, r.deadline_days, r.shared = sub, days, bool(body.shared)
    if r.id is None or "case_id" in body.model_fields_set:  # التعديل دون حقل القضية لا يفك الربط
        r.case_id = body.case_id
    r.due_at = svc.due_from(sub, days)
    if r.status == "late" and svc.aware(r.due_at) > utcnow():
        r.status = "waiting"  # مُدّدت المهلة
    if svc.aware(r.due_at) > utcnow():  # مهلة جديدة: يعود التذكير ليصل في وقته
        r.reminded_late_at = None
        if svc.days_left(r) > int(svc.settings(db).get("remind_days") or 5):
            r.reminded_before_at = None
    r.updated_at = utcnow()


@router.post("")
def create(body: RequestIn, user: User = Depends(use), db: Session = Depends(get_db)):
    r = InfoRequest(owner_id=user.id, status="submitted", attachments=[], history=[])
    _check_case(db, user, body.case_id)
    _apply(db, r, body)
    svc.log(r, user, "سُجّل الطلب")
    db.add(r)
    db.flush()
    record(db, user, "foi.create", "foi", r.id)
    db.commit()
    return svc.view(r, _names(db, [r]), viewer_id=user.id)


@router.get("/export")
def export(fmt: str = "xlsx", status: str = "", user: User = Depends(use), db: Session = Depends(get_db)):
    from marsad.core import exports as ex

    rows = list(db.scalars(select(InfoRequest).where(svc.visible_clause(user)).order_by(InfoRequest.submitted_at)))
    now = utcnow()
    names = _names(db, rows)
    views = [svc.view(r, names, now) for r in rows]
    if status:
        views = [v for v in views if v["status"] == status]
    t = ex.Table("طلبات الحصول على المعلومات",
                 [("authority", "الجهة"), ("subject", "الموضوع"), ("reference", "رقم الطلب"), ("submitted_at", "تاريخ التقديم"),
                  ("deadline_days", "المهلة (أيام)"), ("due_at", "موعد الرد"), ("status_ar", "الحالة"),
                  ("replied_at", "تاريخ الرد"), ("reply_text", "الرد"), ("attachments", "المرفقات"), ("owner", "صاحب الطلب")],
                 [{**v, "submitted_at": datetime.fromisoformat(v["submitted_at"]), "due_at": datetime.fromisoformat(v["due_at"]),
                   "replied_at": datetime.fromisoformat(v["replied_at"]) if v["replied_at"] else None,
                   "attachments": "، ".join(a["name"] for a in v["attachments"])} for v in views],
                 {"subtitle": f"المتأخر منها: {sum(1 for v in views if v['status'] == 'late')}"})
    record(db, user, "foi.export", "foi", "", None, {"fmt": fmt, "count": len(views)})
    db.commit()
    # طلبات المستخدم الخاصة لا تُحفظ نسخة منها في مجلد البيانات المشترك (ولا تدخل النسخ الاحتياطي): تُنزَّل له فقط
    return ex.respond(t, fmt, ex.context(db), key="foi", label="تقرير طلبات المعلومات", title="الطلبات", save=False)


@router.get("/{rid}")
def get_one(rid: int, user: User = Depends(use), db: Session = Depends(get_db)):
    r = _get(db, user, rid)
    return svc.view(r, _names(db, [r]), viewer_id=user.id)


@router.put("/{rid}")
def update(rid: int, body: RequestIn, user: User = Depends(use), db: Session = Depends(get_db)):
    r = _get(db, user, rid)
    if not svc.is_owner(user, r):
        raise HTTPException(403, "يعدّل بيانات الطلب ومشاركته وقضيته صاحبه وحده. تستطيع أنت تحديث الحالة والرد وإضافة المرفقات.")
    if "case_id" in body.model_fields_set and body.case_id != r.case_id:
        _check_case(db, user, body.case_id)
    before = {"due_at": svc.aware(r.due_at).isoformat(), "deadline_days": r.deadline_days}
    _apply(db, r, body)
    if before["deadline_days"] != r.deadline_days or before["due_at"] != svc.aware(r.due_at).isoformat():
        svc.log(r, user, f"تغيّرت المهلة إلى {svc.days_ar(r.deadline_days)}")
    else:
        svc.log(r, user, "عُدّلت بيانات الطلب")
    record(db, user, "foi.update", "foi", r.id)
    db.commit()
    return svc.view(r, _names(db, [r]), viewer_id=user.id)


class StatusIn(BaseModel):
    status: str
    reply_text: str | None = None
    replied_at: str | None = None


@router.post("/{rid}/status")
def set_status(rid: int, body: StatusIn, user: User = Depends(use), db: Session = Depends(get_db)):
    r = _get(db, user, rid)
    if not svc.can_edit(user, r):
        raise HTTPException(403, "يعدّل هذا الطلب صاحبه.")
    if body.status not in svc.STATUSES or body.status == "late":
        raise HTTPException(422, "اختر حالة من القائمة. «متأخر» تُحسب تلقائيًا حين يفوت الموعد.")
    old = r.status
    r.status = body.status
    if body.reply_text is not None:
        from marsad.text import clean_input

        r.reply_text = clean_input(body.reply_text, multiline=True)[:50000]
    if body.status in ("partial", "answered", "refused"):
        r.replied_at = _date(body.replied_at, "تاريخ الرد") or r.replied_at or utcnow()
    elif body.status in ("submitted", "waiting"):
        r.replied_at = None
        if svc.aware(r.due_at) <= utcnow():
            r.status = "late"
    r.updated_at = utcnow()
    svc.log(r, user, f"الحالة: {svc.STATUSES.get(old, old)} ← {svc.STATUSES[r.status]}")
    record(db, user, "foi.status", "foi", r.id, {"status": old}, {"status": r.status})
    db.commit()
    return svc.view(r, _names(db, [r]), viewer_id=user.id)


@router.post("/{rid}/attachments")
def attach(rid: int, file: UploadFile = File(...), user: User = Depends(use), db: Session = Depends(get_db)):
    r = _get(db, user, rid)
    if not svc.can_edit(user, r):
        raise HTTPException(403, "يعدّل هذا الطلب صاحبه.")
    if len(r.attachments or []) >= MAX_ATTACHMENTS:
        raise HTTPException(422, f"لكل طلب {MAX_ATTACHMENTS} مرفقًا على الأكثر.")
    raw = read_upload(file, ATTACH_LIMIT, "المرفق أكبر من 50 ميغابايت.")
    if not raw:
        raise HTTPException(422, "الملف فارغ.")
    from marsad.core.arabic import EXEC_MESSAGE, is_executable

    if is_executable(raw, file.filename or ""):
        raise HTTPException(422, EXEC_MESSAGE)
    sha = hashlib.sha256(raw).hexdigest()
    orig = naming.clean(file.filename or "مرفق", 120) or "مرفق"
    ext = ("." + orig.rsplit(".", 1)[1].lower()[:8]) if "." in orig else ""
    name = naming.file_name("رد", f"{r.authority} {r.subject}", sha, utcnow(), ext)
    rel = naming.save("foi", r.authority, name=name, raw=raw)
    r.attachments = [*(r.attachments or []), {"path": rel, "name": orig, "sha256": sha, "size": len(raw), "added_at": utcnow().isoformat(),
                                              "by": user.id}]
    svc.log(r, user, f"أُرفق ملف: {orig}")
    record(db, user, "foi.attach", "foi", r.id, None, {"sha256": sha})
    db.commit()
    return svc.view(r, _names(db, [r]), viewer_id=user.id)


@router.get("/{rid}/attachments/{idx}")
def download(rid: int, idx: int, user: User = Depends(use), db: Session = Depends(get_db)):
    r = _get(db, user, rid)
    items = r.attachments or []
    if not 0 <= idx < len(items):
        raise HTTPException(404, "المرفق غير موجود.")
    a = items[idx]
    path = data_file(a["path"])
    if not path.exists():
        raise HTTPException(404, "ملف المرفق غير موجود في مجلد البيانات؛ ربما نُقل أو حُذف من خارج البرنامج.")
    from marsad.core.security_mw import attachment_headers

    # يُنزَّل دائمًا ملفًا (لا تُفتح صفحة HTML مرفقة داخل البرنامج)، ولا يُشغَّل فيه شيء
    return FileResponse(path, media_type="application/octet-stream",
                        headers=attachment_headers(naming.attachment(a.get("name") or path.name)))


@router.delete("/{rid}")
def remove(rid: int, user: User = Depends(use), db: Session = Depends(get_db)):
    r = _get(db, user, rid)
    if not svc.is_owner(user, r):
        raise HTTPException(403, "يحذف هذا الطلب صاحبه وحده.")
    db.delete(r)  # المرفقات تبقى في مجلدها (لا يُحذف ملف من جهاز المستخدم)
    record(db, user, "foi.delete", "foi", rid)
    db.commit()
    return {"ok": True}
