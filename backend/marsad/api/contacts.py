"""دفتر المصادر البشرية: خاص بكل مستخدم، مشفّر، ويُشارك مع زملاء بالاسم فقط.

صاحب المصدر وحده يعدّله ويحذفه ويشاركه. من شوركه معه يراه ويسجّل تواصله ويربطه بادّعاء.
لا يظهر في البحث العام، ولا في أي تصدير عام، ولا للمدير.
"""

from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from marsad.api.deps import current_user, read_upload, require
from marsad.audit import record
from marsad.db import get_db
from marsad.desk import contacts as svc
from marsad.models import User
from marsad.models.desk import Contact, ContactLink, ContactShare
from marsad.rbac.service import effective_permissions

router = APIRouter(prefix="/api", tags=["contacts"])
use = require("contacts.use")
IMPORT_LIMIT = 10 * 1024 * 1024


def _fail(e: Exception, code: int = 422):
    raise HTTPException(code, str(e)) from None


def _get(db: Session, user: User, cid: int, own: bool = False) -> Contact:
    c = db.get(Contact, cid)
    # مصدر لا تراه = غير موجود (لا نكشف وجوده)
    if c is None or not svc.can_view(db, user, c):
        raise HTTPException(404, "هذا المصدر غير موجود في جهات اتصالك.")
    if own and c.owner_id != user.id:
        raise HTTPException(403, "هذا المصدر شاركه معك زميل؛ يعدّله صاحبه فقط.")
    return c


class Method(BaseModel):
    kind: str = "other"
    value: str = ""
    label: str = ""


class ContactIn(BaseModel):
    name: str = ""
    title: str = ""
    org: str = ""
    field: str = ""
    methods: list[Method] = []
    reliability: int | None = None
    reliability_reason: str = ""
    notes: str = ""


@router.get("/contacts/meta")
def meta(_: User = Depends(use)):
    return {"methods": svc.METHODS, "log_methods": svc.LOG_METHODS, "reliability": svc.RELIABILITY}


@router.get("/contacts")
def listing(response: Response, q: str = "", field: str = "", min_reliability: int = 0, scope: str = "all",
            limit: int = 500, offset: int = 0, user: User = Depends(use), db: Session = Depends(get_db)):
    out, fields, plain = [], set(), {}
    for c in svc.visible(db, user):
        d = plain[c.id] = svc.data_of(c)  # يُفك تشفير كل مصدر مرة واحدة للتصفية والعرض معًا
        if d.get("field"):
            fields.add(d["field"])
        if scope == "mine" and c.owner_id != user.id or scope == "shared" and c.owner_id == user.id:
            continue
        if field and d.get("field") != field:
            continue
        if min_reliability and (d.get("reliability") or 0) < min_reliability:
            continue
        if q and not svc.matches(d, q):
            continue
        out.append(c)
    total = len(out)
    limit, offset = max(1, min(limit, 2000)), max(0, offset)
    response.headers["X-Total-Count"] = str(total)
    return {"contacts": svc.view_many(db, user, out[offset:offset + limit], plain), "total": total, "fields": sorted(fields)}


@router.post("/contacts")
def create(body: ContactIn, user: User = Depends(use), db: Session = Depends(get_db)):
    try:
        c = svc.create(db, user, body.model_dump())
    except svc.ContactError as e:
        _fail(e)
    record(db, user, "contacts.create", "contact", c.id)
    db.commit()
    return svc.view(db, user, c, full=True)


@router.get("/contacts/colleagues")
def colleagues(user: User = Depends(use), db: Session = Depends(get_db)):
    """زملاء يمكن مشاركة مصدر معهم: حسابات مفعّلة تملك صلاحية الدفتر. الاسم فقط."""
    rows = db.scalars(select(User).where(User.is_active.is_(True), User.id != user.id).order_by(User.full_name))
    return [{"id": u.id, "name": u.full_name or u.email.split("@")[0]} for u in rows if "contacts.use" in effective_permissions(u)]


@router.get("/contacts/export")
def export(fmt: str = "xlsx", user: User = Depends(use), db: Session = Depends(get_db)):
    """تصدير دفترك (وما شوركه معك). لا تُحفظ منه نسخة في مجلدات البرنامج: الدفتر خاص."""
    from marsad.core import exports as ex
    from marsad.core import naming

    rows = [svc.data_of(c) | {"id": c.id, "last": c.last_contacted_at} for c in svc.visible(db, user)]
    record(db, user, "contacts.export", "contact", "", None, {"fmt": fmt, "count": len(rows)})
    db.commit()
    if fmt == "vcf":
        raw = "\r\n".join(svc.vcard(d) for d in rows).encode("utf-8")
        return Response(raw, media_type="text/vcard; charset=utf-8",
                        headers=naming.attachment(f"جهات الاتصال - {naming.today()}.vcf"))
    if fmt not in ("xlsx", "csv"):
        raise HTTPException(422, "اختر Excel أو CSV أو بطاقات اتصال (vCard).")
    t = ex.Table("جهات الاتصال", [("name", "الاسم"), ("title", "الصفة"), ("org", "الجهة"), ("field", "المجال"),
                                  ("methods", "طرق التواصل"), ("reliability", "الموثوقية"), ("reliability_reason", "سبب الموثوقية"),
                                  ("last", "آخر تواصل"), ("notes", "ملاحظات")],
                 [{"name": d["name"], "title": d.get("title", ""), "org": d.get("org", ""), "field": d.get("field", ""),
                   "methods": "، ".join(f"{svc.METHODS.get(m['kind'], m['kind'])}: {m['value']}" for m in d.get("methods", [])),
                   "reliability": d.get("reliability") or "", "reliability_reason": d.get("reliability_reason", ""),
                   "last": d["last"], "notes": d.get("notes", "")} for d in rows],
                 {"notice": "بيانات خاصة: احفظ الملف في مكان آمن ولا ترسله إلا لمن يحق له."})
    return ex.respond(t, fmt, ex.context(db), key="exports", label="جهات الاتصال", title="مصادري", save=False)


@router.post("/contacts/import")
def import_contacts(file: UploadFile = File(...), commit: bool = Form(False), skip_duplicates: bool = Form(True),
                    user: User = Depends(use), db: Session = Depends(get_db)):
    """المعاينة أولًا (commit=false): ما سيُضاف وما يُرفض ولماذا. ثم الإضافة (commit=true)."""
    raw = read_upload(file, IMPORT_LIMIT, "الملف أكبر من 10 ميغابايت. قسّمه إلى ملفات أصغر.")
    try:
        rows, info = svc.parse(raw, file.filename or "")
    except svc.ContactError as e:
        _fail(e)
    if len(rows) > svc.MAX_IMPORT:
        info["note"] = f"في الملف {len(rows)} سطرًا؛ يُستورد أول {svc.MAX_IMPORT} فقط في المرة الواحدة."
    pv = svc.preview(db, user, rows)
    if not commit:
        return {"info": info, "rows": pv, "ok": sum(1 for r in pv if r["data"]), "errors": sum(1 for r in pv if r["error"])}
    added = 0
    for r in pv:
        if not r["data"] or (skip_duplicates and r["duplicate"]):
            continue
        svc.create(db, user, r["data"])
        added += 1
    record(db, user, "contacts.import", "contact", "", None, {"added": added, "format": info.get("format", "")})
    db.commit()
    return {"added": added, "skipped": len(pv) - added}


@router.get("/contacts/{cid}")
def get_one(cid: int, user: User = Depends(use), db: Session = Depends(get_db)):
    return svc.view(db, user, _get(db, user, cid), full=True)


@router.put("/contacts/{cid}")
def update(cid: int, body: ContactIn, user: User = Depends(use), db: Session = Depends(get_db)):
    c = _get(db, user, cid, own=True)
    try:
        svc.update(c, body.model_dump())
    except svc.ContactError as e:
        _fail(e)
    record(db, user, "contacts.update", "contact", c.id)
    db.commit()
    return svc.view(db, user, c, full=True)


@router.delete("/contacts/{cid}")
def remove(cid: int, user: User = Depends(use), db: Session = Depends(get_db)):
    c = _get(db, user, cid, own=True)
    db.delete(c)
    record(db, user, "contacts.delete", "contact", cid)
    db.commit()
    return {"ok": True}


class ShareIn(BaseModel):
    user_ids: list[int] = []


@router.put("/contacts/{cid}/share")
def share(cid: int, body: ShareIn, user: User = Depends(use), db: Session = Depends(get_db)):
    """قائمة من يرى هذا المصدر (تستبدل السابقة). قائمة فارغة = خاص بك وحدك."""
    c = _get(db, user, cid, own=True)
    want = {i for i in body.user_ids if i != user.id}
    ok = {u.id for u in db.scalars(select(User).where(User.id.in_(want), User.is_active.is_(True)))
          if "contacts.use" in effective_permissions(u)}
    if want - ok:
        raise HTTPException(422, "بعض من اخترتهم ليس لديهم جهات اتصال أو حساباتهم موقوفة.")
    have = {s.user_id for s in db.scalars(select(ContactShare).where(ContactShare.contact_id == c.id))}
    db.execute(delete(ContactShare).where(ContactShare.contact_id == c.id, ContactShare.user_id.not_in(ok or {-1})))
    for uid in ok - have:
        db.add(ContactShare(contact_id=c.id, user_id=uid, shared_by=user.id))
    record(db, user, "contacts.share", "contact", c.id, {"users": sorted(have)}, {"users": sorted(ok)})
    db.commit()
    return svc.view(db, user, c, full=True)


class LogIn(BaseModel):
    at: str | None = None
    method: str = "call"
    note: str = ""


def _when(s: str | None) -> datetime | None:
    if not s:
        return None
    try:
        d = datetime.fromisoformat(s)
    except ValueError:
        raise HTTPException(422, "التاريخ غير صحيح. اختره من التقويم.") from None
    return d if d.tzinfo else d.replace(tzinfo=ZoneInfo("Asia/Amman"))


@router.post("/contacts/{cid}/log")
def add_log(cid: int, body: LogIn, user: User = Depends(use), db: Session = Depends(get_db)):
    c = _get(db, user, cid)
    try:
        svc.add_log(db, user, c, _when(body.at), body.method, body.note)
    except svc.ContactError as e:
        _fail(e)
    db.commit()
    return svc.view(db, user, c, full=True)


class LinkIn(BaseModel):
    kind: str
    target_id: int
    note: str = ""


@router.post("/contacts/{cid}/links")
def add_link(cid: int, body: LinkIn, user: User = Depends(use), db: Session = Depends(get_db)):
    c = _get(db, user, cid)
    perms = effective_permissions(user)
    if body.kind == "entity":
        from marsad.models.analysis import Entity

        if "monitor.view" not in perms:
            raise HTTPException(403, "ربط المصدر بشخص أو جهة يحتاج صلاحية «عرض المرصد». اطلبها من المدير.")
        if db.get(Entity, body.target_id) is None:
            raise HTTPException(404, "هذا الشخص أو الجهة غير موجود.")
    elif body.kind == "claim":
        from marsad.models.claims import Claim

        if not {"monitor.view", "claims.create", "verdicts.approve"} & perms:
            raise HTTPException(403, "لا تملك صلاحية الادّعاءات.")
        if db.get(Claim, body.target_id) is None:
            raise HTTPException(404, "هذا الادّعاء غير موجود.")
    else:
        raise HTTPException(422, "اربط المصدر بشخص أو جهة، أو بادّعاء.")
    exists = db.scalar(select(ContactLink).where(ContactLink.contact_id == c.id, ContactLink.kind == body.kind,
                                                 ContactLink.target_id == body.target_id))
    if exists is None:
        db.add(ContactLink(contact_id=c.id, kind=body.kind, target_id=body.target_id, added_by=user.id,
                           note_enc=svc.enc(body.note.strip()[:1000]) if body.note.strip() else ""))
        record(db, user, "contacts.link", "contact", c.id, None, {"kind": body.kind, "target_id": body.target_id})
    db.commit()
    return svc.view(db, user, c, full=True)


@router.delete("/contacts/{cid}/links/{lid}")
def remove_link(cid: int, lid: int, user: User = Depends(use), db: Session = Depends(get_db)):
    c = _get(db, user, cid)
    ln = db.get(ContactLink, lid)
    if ln is None or ln.contact_id != c.id:
        raise HTTPException(404, "غير موجود")
    if c.owner_id != user.id and ln.added_by != user.id:
        raise HTTPException(403, "يزيل هذا الربط صاحب المصدر أو من أضافه.")
    db.delete(ln)
    db.commit()
    return svc.view(db, user, c, full=True)


def _linked(db: Session, user: User, kind: str, tid: int) -> list[dict]:
    if "contacts.use" not in effective_permissions(user):
        return []
    rows = db.execute(select(Contact, ContactLink).join(ContactLink, ContactLink.contact_id == Contact.id)
                      .where(ContactLink.kind == kind, ContactLink.target_id == tid, svc.visible_ids_clause(user))).all()
    out = []
    for c, ln in rows:
        d = svc.data_of(c)
        out.append({"contact_id": c.id, "link_id": ln.id, "name": d["name"], "title": d.get("title", ""), "org": d.get("org", ""),
                    "reliability": d.get("reliability"), "note": svc.dec(ln.note_enc, ""), "mine": c.owner_id == user.id})
    return out


@router.get("/claims/{cid}/contacts")
def claim_contacts(cid: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """المصادر التي استُشيرت في هذا الادّعاء، مما تراه أنت فقط (مصادر زملائك الخاصة لا تظهر)."""
    return _linked(db, user, "claim", cid)


@router.get("/entities/{eid}/contacts")
def entity_contacts(eid: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return _linked(db, user, "entity", eid)
