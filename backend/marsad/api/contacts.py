"""دفتر المصادر البشرية: خاص بكل مستخدم، مشفّر، ويُشارك مع زملاء بالاسم فقط.

صاحب المصدر وحده يعدّله ويحذفه ويشاركه. من شوركه معه يراه ويسجّل تواصله ويربطه بشائعة.
لا يظهر في البحث العام، ولا في أي تصدير عام، ولا للمدير.
"""

from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from marsad.api.deps import SESSION_COOKIE, current_user, read_upload, require
from marsad.audit import record
from marsad.db import get_db
from marsad.desk import contacts as svc
from marsad.desk import vault
from marsad.models import User
from marsad.models.desk import Contact, ContactKey, ContactLink, ContactShare
from marsad.rbac.service import effective_permissions

router = APIRouter(prefix="/api", tags=["contacts"])
use = require("contacts.use")
IMPORT_LIMIT = 10 * 1024 * 1024


def _fail(e: Exception, code: int = 422):
    raise HTTPException(code, str(e)) from None


def _ring(request: Request, user: User, db: Session) -> vault.Keyring:
    return vault.Keyring(db, user, vault.session_priv(db, user, request.cookies.get(SESSION_COOKIE)))


def keyring(request: Request, user: User = Depends(use), db: Session = Depends(get_db)) -> vault.Keyring:
    """مفاتيح دفتر هذا المستخدم في هذا الطلب (من جلسة دخوله)."""
    return _ring(request, user, db)


def _locked(e: Exception):
    raise HTTPException(423, str(e)) from None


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
    allow_duplicate: bool = False  # مصدر جديد باسم موجود في دفترك: يُضاف فقط بعد تأكيد صريح


@router.get("/contacts/meta")
def meta(_: User = Depends(use)):
    return {"methods": svc.METHODS, "log_methods": svc.LOG_METHODS, "reliability": svc.RELIABILITY}


@router.get("/contacts")
def listing(request: Request, response: Response, q: str = "", field: str = "", min_reliability: int = 0, scope: str = "all",
            limit: int = 500, offset: int = 0, user: User = Depends(use), db: Session = Depends(get_db)):
    out, fields, plain = [], set(), {}
    ring = _ring(request, user, db)
    rows = svc.visible(db, user)
    ring.preload([c.id for c in rows])
    for c in rows:
        d = plain[c.id] = svc.data_of(c, ring)  # يُفك تشفير كل مصدر مرة واحدة للتصفية والعرض معًا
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
    return {"contacts": svc.view_many(db, user, out[offset:offset + limit], plain, ring), "total": total, "fields": sorted(fields),
            "locked": sum(1 for d in plain.values() if d.get("locked"))}


@router.post("/contacts")
def create(body: ContactIn, user: User = Depends(use), db: Session = Depends(get_db), ring: vault.Keyring = Depends(keyring)):
    data = body.model_dump()
    allow = data.pop("allow_duplicate", False)
    try:
        if not allow and any(r.get("duplicate") for r in svc.preview(db, user, [data], ring)):
            from fastapi.responses import JSONResponse

            return JSONResponse({"detail": f"في دفترك مصدر بالاسم نفسه («{data.get('name', '')}»). افتحه من القائمة، أو أضف هذا مصدرًا ثانيًا.",
                                 "duplicate": True}, status_code=409)
        c = svc.create(db, user, data, ring)
    except svc.ContactError as e:
        _fail(e)
    except vault.VaultLocked as e:
        _locked(e)
    record(db, user, "contacts.create", "contact", c.id)
    db.commit()
    return svc.view(db, user, c, full=True, ring=ring)


@router.get("/contacts/colleagues")
def colleagues(user: User = Depends(use), db: Session = Depends(get_db)):
    """زملاء يمكن مشاركة مصدر معهم: حسابات مفعّلة تملك صلاحية الدفتر. الاسم فقط."""
    rows = db.scalars(select(User).where(User.is_active.is_(True), User.id != user.id).order_by(User.full_name))
    return [{"id": u.id, "name": u.full_name or u.email.split("@")[0]} for u in rows if "contacts.use" in effective_permissions(u)]


@router.get("/contacts/export")
def export(fmt: str = "xlsx", user: User = Depends(use), db: Session = Depends(get_db), ring: vault.Keyring = Depends(keyring)):
    """تصدير دفترك (وما شوركه معك). لا تُحفظ منه نسخة في مجلدات البرنامج: الدفتر خاص."""
    from marsad.core import exports as ex
    from marsad.core import naming

    vis = svc.visible(db, user)
    ring.preload([c.id for c in vis])
    rows = [svc.data_of(c, ring) | {"id": c.id, "last": c.last_contacted_at} for c in vis]
    rows = [d for d in rows if not d.get("locked")]
    record(db, user, "contacts.export", "contact", "", None, {"fmt": fmt, "count": len(rows)})
    if len(rows) >= 20:  # تصدير كبير من دفتر المصادر يصل تنبيهًا لبقية المدراء والمحرّرين (K2)
        from marsad.org import sensitive

        record(db, user, "export.large", "contact", "", None, {"what": "دفتر المصادر", "count": len(rows)})
        sensitive.alert(db, user, "export.large", f"صدّر {len(rows)} مصدرًا من دفتر المصادر")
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
                    user: User = Depends(use), db: Session = Depends(get_db), ring: vault.Keyring = Depends(keyring)):
    """المعاينة أولًا (commit=false): ما سيُضاف وما يُرفض ولماذا. ثم الإضافة (commit=true)."""
    raw = read_upload(file, IMPORT_LIMIT, "الملف أكبر من 10 ميغابايت. قسّمه إلى ملفات أصغر.")
    try:
        rows, info = svc.parse(raw, file.filename or "")
    except svc.ContactError as e:
        _fail(e)
    if len(rows) > svc.MAX_IMPORT:
        info["note"] = f"في الملف {len(rows)} سطرًا؛ يُستورد أول {svc.MAX_IMPORT} فقط في المرة الواحدة."
    pv = svc.preview(db, user, rows, ring)
    if not commit:
        return {"info": info, "rows": pv, "ok": sum(1 for r in pv if r["data"]), "errors": sum(1 for r in pv if r["error"])}
    added = 0
    for r in pv:
        if not r["data"] or (skip_duplicates and r["duplicate"]):
            continue
        try:
            svc.create(db, user, r["data"], ring)
        except vault.VaultLocked as e:
            _locked(e)
        added += 1
    record(db, user, "contacts.import", "contact", "", None, {"added": added, "format": info.get("format", "")})
    db.commit()
    return {"added": added, "skipped": len(pv) - added}


@router.get("/contacts/{cid}")
def get_one(cid: int, user: User = Depends(use), db: Session = Depends(get_db), ring: vault.Keyring = Depends(keyring)):
    return svc.view(db, user, _get(db, user, cid), full=True, ring=ring)


@router.put("/contacts/{cid}")
def update(cid: int, body: ContactIn, user: User = Depends(use), db: Session = Depends(get_db), ring: vault.Keyring = Depends(keyring)):
    c = _get(db, user, cid, own=True)
    try:
        svc.update(c, body.model_dump(exclude={"allow_duplicate"}), ring)
    except svc.ContactError as e:
        _fail(e)
    except vault.VaultLocked as e:
        _locked(e)
    record(db, user, "contacts.update", "contact", c.id)
    db.commit()
    return svc.view(db, user, c, full=True, ring=ring)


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
def share(cid: int, body: ShareIn, user: User = Depends(use), db: Session = Depends(get_db), ring: vault.Keyring = Depends(keyring)):
    """قائمة من يرى هذا المصدر (تستبدل السابقة). قائمة فارغة = خاص بك وحدك."""
    c = _get(db, user, cid, own=True)
    want = {i for i in body.user_ids if i != user.id}
    ok = {u.id for u in db.scalars(select(User).where(User.id.in_(want), User.is_active.is_(True)))
          if "contacts.use" in effective_permissions(u)}
    if want - ok:
        raise HTTPException(422, "بعض من اخترتهم ليس لديهم جهات اتصال أو حساباتهم موقوفة.")
    have = {s.user_id for s in db.scalars(select(ContactShare).where(ContactShare.contact_id == c.id))}
    if c.data_enc.startswith(vault.PREFIX) and ok - have:  # مصدر بالتشفير الخاص: يُغلَّف مفتاحه لكل زميل جديد
        dek = ring.dek(c.id)
        if dek is None:
            _locked(vault.VaultLocked("دفتر مصادرك مقفل في هذه الجلسة. افتحه بكلمة مرورك ثم أعد المحاولة."))
        try:
            for u in db.scalars(select(User).where(User.id.in_(ok - have))):
                ring.grant(c.id, dek, u)
        except vault.VaultLocked as e:
            db.rollback()
            _fail(e)
    db.execute(delete(ContactShare).where(ContactShare.contact_id == c.id, ContactShare.user_id.not_in(ok or {-1})))
    # من أُلغيت مشاركته يفقد مفتاح المصدر أيضًا (لا يبقى عنده ما يفتحه)
    db.execute(delete(ContactKey).where(ContactKey.contact_id == c.id, ContactKey.user_id != user.id,
                                        ContactKey.user_id.not_in(ok or {-1})))
    for uid in ok - have:
        db.add(ContactShare(contact_id=c.id, user_id=uid, shared_by=user.id))
    record(db, user, "contacts.share", "contact", c.id, {"users": sorted(have)}, {"users": sorted(ok)})
    db.commit()
    return svc.view(db, user, c, full=True, ring=ring)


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
def add_log(cid: int, body: LogIn, user: User = Depends(use), db: Session = Depends(get_db), ring: vault.Keyring = Depends(keyring)):
    c = _get(db, user, cid)
    if body.note.strip() and c.data_enc.startswith(vault.PREFIX) and ring.dek(c.id) is None:
        _locked(vault.VaultLocked("دفتر مصادرك مقفل في هذه الجلسة. افتحه بكلمة مرورك ثم أعد المحاولة."))
    try:
        svc.add_log(db, user, c, _when(body.at), body.method, body.note, ring)
    except svc.ContactError as e:
        _fail(e)
    db.commit()
    return svc.view(db, user, c, full=True, ring=ring)


class LinkIn(BaseModel):
    kind: str
    target_id: int
    note: str = ""


@router.post("/contacts/{cid}/links")
def add_link(cid: int, body: LinkIn, user: User = Depends(use), db: Session = Depends(get_db), ring: vault.Keyring = Depends(keyring)):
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
            raise HTTPException(403, "لا تملك صلاحية الشائعات.")
        if db.get(Claim, body.target_id) is None:
            raise HTTPException(404, "هذه الشائعة غير موجودة.")
    else:
        raise HTTPException(422, "اربط المصدر بشخص أو جهة، أو بشائعة.")
    exists = db.scalar(select(ContactLink).where(ContactLink.contact_id == c.id, ContactLink.kind == body.kind,
                                                 ContactLink.target_id == body.target_id))
    if exists is None:
        db.add(ContactLink(contact_id=c.id, kind=body.kind, target_id=body.target_id, added_by=user.id,
                           note_enc=svc.enc(body.note.strip()[:1000], ring, c.id) if body.note.strip() else ""))
        record(db, user, "contacts.link", "contact", c.id, None, {"kind": body.kind, "target_id": body.target_id})
    db.commit()
    return svc.view(db, user, c, full=True, ring=ring)


@router.delete("/contacts/{cid}/links/{lid}")
def remove_link(cid: int, lid: int, user: User = Depends(use), db: Session = Depends(get_db), ring: vault.Keyring = Depends(keyring)):
    c = _get(db, user, cid)
    ln = db.get(ContactLink, lid)
    if ln is None or ln.contact_id != c.id:
        raise HTTPException(404, "غير موجود")
    if c.owner_id != user.id and ln.added_by != user.id:
        raise HTTPException(403, "يزيل هذا الربط صاحب المصدر أو من أضافه.")
    db.delete(ln)
    db.commit()
    return svc.view(db, user, c, full=True, ring=ring)


def _linked(db: Session, user: User, kind: str, tid: int, ring: vault.Keyring | None = None) -> list[dict]:
    if "contacts.use" not in effective_permissions(user):
        return []
    rows = db.execute(select(Contact, ContactLink).join(ContactLink, ContactLink.contact_id == Contact.id)
                      .where(ContactLink.kind == kind, ContactLink.target_id == tid, svc.visible_ids_clause(user))).all()
    out = []
    for c, ln in rows:
        d = svc.data_of(c, ring)
        out.append({"contact_id": c.id, "link_id": ln.id, "name": d["name"], "title": d.get("title", ""), "org": d.get("org", ""),
                    "reliability": d.get("reliability"), "note": svc.dec(ln.note_enc, "", ring, c.id), "mine": c.owner_id == user.id,
                    "locked": bool(d.get("locked"))})
    return out


@router.get("/claims/{cid}/contacts")
def claim_contacts(cid: int, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """المصادر التي استُشيرت في هذه الشائعة، مما تراه أنت فقط (مصادر زملائك الخاصة لا تظهر)."""
    return _linked(db, user, "claim", cid, _ring(request, user, db))


@router.get("/entities/{eid}/contacts")
def entity_contacts(eid: int, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return _linked(db, user, "entity", eid, _ring(request, user, db))


# ---------- خزنة الدفتر (تشفير خاص بكل مستخدم) ----------

VISIBILITY = {
    "private": "الاسم والصفة والجهة والمجال وطرق التواصل والموثوقية وسببها والملاحظات، وملاحظات التواصل والروابط: "
               "مشفّرة بمفتاح لا يفتحه إلا أنت ومن شاركت المصدر معه. لا يقرؤها المدير، ولا من يملك النسخ الاحتياطية أو قاعدة البيانات.",
    "metadata": "ما يظهر لمن يدير الخادم أو يملك النسخ: عدد مصادرك، تواريخ الإضافة والتعديل والتواصل، وسيلة كل تواصل "
                "(مكالمة، لقاء…)، مع من شاركت كل مصدر، وأي شائعة أو شخص أو جهة رُبط به.",
    "warning": "إن نسيت كلمة مرورك وأعاد المدير تعيينها، تفتح دفترك برمز الاسترداد. إن فقدت كلمة المرور ورمز الاسترداد معًا "
               "ضاعت مصادرك المشفّرة، ولا يستطيع أحد استرجاعها، ولا المدير.",
}


def _token(request: Request) -> str | None:
    return request.cookies.get(SESSION_COOKIE)


@router.get("/me/vault")
def vault_state(request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return {**vault.state(db, user, _token(request)), "visibility": VISIBILITY}


class VaultPassIn(BaseModel):
    password: str = Field(max_length=1024)


@router.post("/me/vault/unlock")
def vault_unlock(body: VaultPassIn, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    try:
        st = vault.unlock(db, user, body.password, _token(request))
    except vault.VaultLocked as e:
        _fail(e, 403)
    from marsad.org import sensitive

    if st == "ready" and sensitive.off_hours():  # فتح الدفتر خارج ساعات العمل يصل تنبيهًا (K2)
        record(db, user, "vault.unlock_off_hours", "user", str(user.id))
        sensitive.alert(db, user, "vault.unlock_off_hours", "فتح دفتر المصادر خارج ساعات العمل")
    db.commit()
    if st == "needs_recovery":
        raise HTTPException(409, "تغيّرت كلمة مرورك منذ أُقفل الدفتر (إعادة تعيين من المدير؟). افتحه برمز الاسترداد.")
    return {**vault.state(db, user, _token(request)), "visibility": VISIBILITY}


@router.post("/me/vault/recovery-code")
def vault_recovery_code(request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """رمز استرداد جديد يُعرض مرة واحدة (يُبطل السابق)."""
    try:
        code = vault.make_recovery_code(db, user, _token(request))
    except vault.VaultLocked as e:
        _locked(e)
    record(db, user, "vault.recovery_code", "user", str(user.id))
    db.commit()
    return {"code": code, "note": "اكتبه على ورقة واحفظه بعيدًا عن جهازك. لن يظهر مرة أخرى. هو وحده يفتح دفترك إن نسيت كلمة مرورك."}


class RecoverIn(BaseModel):
    code: str = Field(max_length=64)
    password: str = Field(max_length=1024)


@router.post("/me/vault/recover")
def vault_recover(body: RecoverIn, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    try:
        vault.recover(db, user, body.code, body.password, _token(request))
    except vault.VaultLocked as e:
        _fail(e, 403)
    record(db, user, "vault.recovered", "user", str(user.id))
    vault.migrate_legacy(db)
    db.commit()
    return {**vault.state(db, user, _token(request)), "visibility": VISIBILITY}


class StartOverIn(BaseModel):
    password: str = Field(max_length=1024)
    confirm: str = Field(max_length=40)


@router.post("/me/vault/start-over")
def vault_start_over(body: StartOverIn, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """لمن فقد كلمة مرور الدفتر ورمز الاسترداد: دفتر جديد. المصادر المشفّرة السابقة لا تُحذف وتبقى مقفلة."""
    if body.confirm.strip() != "دفتر جديد":
        raise HTTPException(422, "اكتب «دفتر جديد» للتأكيد")
    try:
        n = vault.start_over(db, user, body.password, _token(request))
    except vault.VaultLocked as e:
        _fail(e, 403)
    record(db, user, "vault.start_over", "user", str(user.id), None, {"locked_contacts": n})
    db.commit()
    return {**vault.state(db, user, _token(request)), "visibility": VISIBILITY, "locked_contacts": n}


class RetiredIn(BaseModel):
    code: str = Field(max_length=64)


@router.post("/me/vault/recover-old")
def vault_recover_old(body: RetiredIn, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """رمز استرداد قديم وُجد بعد «دفتر جديد»: يفتح المصادر التي بقيت مقفلة."""
    try:
        n = vault.recover_retired(db, user, body.code, _token(request))
    except vault.VaultLocked as e:
        _fail(e, 403)
    db.commit()
    return {"reopened": n}
