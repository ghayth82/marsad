"""الإدارة: المستخدمون وأدوارهم المتعددة، الصلاحيات الفردية، الأدوار، القوالب، التخزين، السجل."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from marsad import preferences as prefs
from marsad.api.deps import require
from marsad.auth import service as auth
from marsad.auth import throttle
from marsad.core import storage_config
from marsad.db import get_db
from marsad.models import Role, User
from marsad.rbac import service as rbac
from marsad.rbac.permissions import PERMISSIONS

router = APIRouter(prefix="/api/admin", tags=["admin"])
manage_users = require("users.manage")
manage_system = require("system.manage")


def _fail(e: Exception, code: int = 409):
    raise HTTPException(code, str(e)) from None


def _role(db: Session, key: str) -> Role:
    role = db.scalar(select(Role).where(Role.key == key))
    if role is None:
        raise HTTPException(404, f"لا يوجد دور: {key}")
    return role


def _user(db: Session, user_id: int) -> User:
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(404, "المستخدم غير موجود")
    return user


def user_out(u: User) -> dict:
    return {"id": u.id, "email": u.email, "full_name": u.full_name, "is_active": u.is_active,
            "totp_enabled": u.totp_enabled, "has_password": bool(u.password_hash),
            "last_login_at": u.last_login_at.isoformat() if u.last_login_at else None,
            "locked": throttle.locked(u.email), **rbac.explain(u)}


def role_out(r: Role) -> dict:
    return {"key": r.key, "id": r.id, "name_ar": r.name_ar, "name_en": r.name_en,
            "description": r.description, "builtin": r.builtin, "priority": r.priority,
            "permissions": sorted(rp.permission for rp in r.permissions)}


# ---------- الصلاحيات والأدوار ----------

@router.get("/permissions")
def permissions(_: User = Depends(manage_users)):
    return [{"key": k, **v} for k, v in PERMISSIONS.items()]


@router.get("/roles")
def roles(_: User = Depends(manage_users), db: Session = Depends(get_db)):
    return [role_out(r) for r in db.scalars(select(Role).order_by(Role.priority, Role.id))]


class RoleIn(BaseModel):
    key: str = ""  # يُولَّد من الاسم العربي إن تُرك فارغًا؛ لا يُطلب من المدير كتابة مفتاح إنجليزي
    name_ar: str
    name_en: str = ""
    description: str = ""
    permissions: list[str]
    priority: int = 100


_TRANSLIT = dict(zip("ابتثجحخدذرزسشصضطظعغفقكلمنهويةىءأإآؤئ",
                     ["a", "b", "t", "th", "j", "h", "kh", "d", "th", "r", "z", "s", "sh", "s", "d", "t", "z", "a", "gh", "f",
                      "q", "k", "l", "m", "n", "h", "w", "y", "a", "a", "", "a", "i", "a", "w", "y"]))


def role_key(db: Session, name: str) -> str:
    """مفتاح داخلي من الاسم العربي («مدقق صور» ← mdqq_swr)، فريد، وrole_N إن لم يبقَ منه شيء."""
    import re

    t = "".join(_TRANSLIT.get(ch, ch) for ch in (name or "").strip().lower())
    t = re.sub(r"[^a-z0-9]+", "_", t).strip("_")[:40] or "role"
    taken = set(db.scalars(select(Role.key)))
    if t not in taken and t != "role":
        return t
    n = 2
    while f"{t}_{n}" in taken:
        n += 1
    return f"{t}_{n}"


@router.post("/roles")
def create_role(body: RoleIn, actor: User = Depends(manage_users), db: Session = Depends(get_db)):
    if not body.name_ar.strip():
        raise HTTPException(422, "اكتب اسم الدور")
    key = body.key.strip().lower() or role_key(db, body.name_ar)
    try:
        role = rbac.create_role(db, actor, key, body.name_ar.strip(), body.permissions,
                                body.description, body.name_en, body.priority)
    except rbac.PermissionError_ as e:
        _fail(e)
    db.commit()
    return role_out(role)


class PermsIn(BaseModel):
    permissions: list[str]


@router.put("/roles/{key}/permissions")
def set_role_perms(key: str, body: PermsIn, actor: User = Depends(manage_users), db: Session = Depends(get_db)):
    role = _role(db, key)
    try:
        rbac.set_role_permissions(db, actor, role, body.permissions)
    except rbac.PermissionError_ as e:
        _fail(e)
    db.commit()
    return role_out(_role(db, key))


@router.delete("/roles/{key}")
def delete_role(key: str, actor: User = Depends(manage_users), db: Session = Depends(get_db)):
    try:
        rbac.delete_role(db, actor, _role(db, key))
    except rbac.PermissionError_ as e:
        _fail(e)
    db.commit()
    return {"ok": True}


@router.get("/roles/{key}/template")
def get_template(key: str, _: User = Depends(manage_users), db: Session = Depends(get_db)):
    from marsad.models import RoleTemplate

    tpl = db.get(RoleTemplate, _role(db, key).id)
    return tpl.data if tpl else {}


@router.put("/roles/{key}/template")
def put_template(key: str, data: dict, actor: User = Depends(manage_users), db: Session = Depends(get_db)):
    try:
        out = prefs.set_role_template(db, actor, _role(db, key).id, data)
    except ValueError as e:
        _fail(e, 422)
    db.commit()
    return out


# ---------- المستخدمون ----------

class RoleAssign(BaseModel):
    key: str
    expires_at: datetime | None = None


class UserIn(BaseModel):
    email: str = Field(max_length=255)
    full_name: str = Field("", max_length=200)
    roles: list[RoleAssign]


@router.get("/users")
def list_users(_: User = Depends(manage_users), db: Session = Depends(get_db)):
    return [user_out(u) for u in db.scalars(select(User).order_by(User.id))]


@router.post("/users")
def create_user(body: UserIn, actor: User = Depends(manage_users), db: Session = Depends(get_db)):
    email = auth.normalize_email(body.email)
    if "@" not in email:
        raise HTTPException(422, "البريد غير صحيح")
    if db.scalar(select(User).where(User.email == email)):
        raise HTTPException(409, "يوجد مستخدم بهذا البريد")
    if not body.roles:
        raise HTTPException(422, "اختر دورًا واحدًا على الأقل")
    user = User(email=email, full_name=body.full_name)
    db.add(user)
    db.flush()
    for ra in body.roles:
        rbac.assign_role(db, actor, user, _role(db, ra.key), ra.expires_at)
    token = auth.create_invite(db, actor, user)
    db.commit()
    # الرابط يُعرض للمدير ليرسله بنفسه؛ البرنامج لا يرسل بريدًا باسمه
    return {"user": user_out(user), "invite_token": token}


@router.post("/users/{user_id}/invite")
def reinvite(user_id: int, actor: User = Depends(manage_users), db: Session = Depends(get_db)):
    """رابط دعوة جديد لحساب لم يُفعَّل بعد فقط. الحساب المفعّل لا يُستولى عليه برابط دعوة."""
    user = _user(db, user_id)
    try:
        token = auth.create_invite(db, actor, user)
    except auth.AuthError as e:
        _fail(e)
    db.commit()
    return {"invite_token": token}


@router.post("/users/{user_id}/password-reset")
def password_reset(user_id: int, actor: User = Depends(manage_users), db: Session = Depends(get_db)):
    """«إعادة تعيين كلمة المرور» صراحةً: تُمسح كلمة المرور وتُنهى الجلسات وتُلغى رموز الإرسال ويُبلَّغ صاحب الحساب،
    ويُسجَّل باسم المدير. المدير لا يعيد تعيين كلمة مروره هو من هنا (يغيّرها من «تفضيلاتي»)."""
    user = _user(db, user_id)
    if user.id == actor.id:
        raise HTTPException(409, "غيّر كلمة مرورك من «تفضيلاتي ← الأمان».")
    if not user.password_hash:
        raise HTTPException(409, "هذا الحساب لم يُفعَّل بعد؛ أنشئ «رابط دعوة جديد» بدلًا من ذلك.")
    token, n = auth.reset_password(db, actor, user)
    throttle.unlock(user.email)
    db.commit()
    return {"invite_token": token, "share_tokens_revoked": n, "two_step_kept": bool(user.totp_enabled),
            "user": user_out(user)}


class RolesSet(BaseModel):
    roles: list[RoleAssign]


@router.put("/users/{user_id}/roles")
def set_roles(user_id: int, body: RolesSet, actor: User = Depends(manage_users), db: Session = Depends(get_db)):
    user = _user(db, user_id)
    try:
        rbac.set_user_roles(db, actor, user, [(_role(db, r.key), r.expires_at) for r in body.roles])
    except rbac.PermissionError_ as e:
        _fail(e)
    db.commit()
    return user_out(_user(db, user_id))


class OverrideIn(BaseModel):
    permission: str
    effect: str | None  # grant | deny | null لإزالة الاستثناء
    expires_at: datetime | None = None


@router.put("/users/{user_id}/permissions")
def set_override(user_id: int, body: OverrideIn, actor: User = Depends(manage_users),
                 db: Session = Depends(get_db)):
    user = _user(db, user_id)
    try:
        rbac.set_override(db, actor, user, body.permission, body.effect, body.expires_at)
    except rbac.PermissionError_ as e:
        _fail(e)
    db.commit()
    return user_out(_user(db, user_id))


class ActiveIn(BaseModel):
    active: bool


@router.put("/users/{user_id}/active")
def set_active(user_id: int, body: ActiveIn, actor: User = Depends(manage_users), db: Session = Depends(get_db)):
    user = _user(db, user_id)
    try:
        rbac.set_user_active(db, actor, user, body.active)
        if not body.active:
            auth.end_all_sessions(db, user)
            # الإيقاف يلغي رموز «أرسل إلى المرصد» نهائيًا؛ لا تعود صالحة إن فُعّل الحساب لاحقًا
            auth.revoke_share_tokens(db, user)
    except rbac.PermissionError_ as e:
        _fail(e)
    db.commit()
    return user_out(user)


@router.post("/users/{user_id}/unlock")
def unlock(user_id: int, actor: User = Depends(manage_users), db: Session = Depends(get_db)):
    user = _user(db, user_id)
    user.locked_until, user.failed_logins = None, 0
    throttle.unlock(user.email)
    from marsad.audit import record

    record(db, actor, "user.unlock", "user", str(user.id))
    db.commit()
    return user_out(user)


@router.delete("/users/{user_id}/totp")
def reset_totp(user_id: int, actor: User = Depends(manage_users), db: Session = Depends(get_db)):
    user = _user(db, user_id)
    auth.disable_totp(db, actor, user)
    db.commit()
    return user_out(user)


# ---------- سياسة الأمان ----------

class Require2faIn(BaseModel):
    roles: list[str] = Field(default_factory=list, max_length=50)


@router.get("/settings/security")
def get_security_policy(_: User = Depends(manage_users), db: Session = Depends(get_db)):
    """سياسة اختيارية: أدوار يُلزم أصحابها بالتحقق بخطوتين، ومن منهم لم يفعّله بعد."""
    roles = list(rbac.get_setting(db, auth.REQUIRE_2FA_KEY, []) or [])
    missing = [user_out(u) for u in db.scalars(select(User).where(User.is_active.is_(True)))
               if not u.totp_enabled and any(ur.role and ur.role.key in roles for ur in u.roles)]
    return {"require_2fa_roles": roles, "missing": missing}


@router.put("/settings/security")
def put_security_policy(body: Require2faIn, actor: User = Depends(manage_users), db: Session = Depends(get_db)):
    known = {r.key for r in db.scalars(select(Role))}
    roles = sorted({r for r in body.roles if r in known})
    rbac.set_setting(db, auth.REQUIRE_2FA_KEY, roles, actor)  # يُسجَّل في سجل العمليات «تغيير إعداد»
    db.commit()
    return get_security_policy(actor, db)


class IdleIn(BaseModel):
    minutes: int = Field(ge=0, le=24 * 60)
    privileged_minutes: int = Field(ge=0, le=24 * 60)
    privileged_roles: list[str] = Field(default_factory=list, max_length=50)


@router.get("/settings/session")
def get_idle_policy(_: User = Depends(manage_users), db: Session = Depends(get_db)):
    """إنهاء الجلسة بعد عدم النشاط: مدة للجميع، وأقصر لأدوار حساسة (المدير والمحرّر افتراضيًا). 0 = لا ينتهي بعدم النشاط."""
    from marsad.config import get_settings

    return {**auth.idle_policy(db), "absolute_hours": get_settings().session_hours}


@router.put("/settings/session")
def put_idle_policy(body: IdleIn, actor: User = Depends(manage_users), db: Session = Depends(get_db)):
    known = {r.key for r in db.scalars(select(Role))}
    for m in (body.minutes, body.privileged_minutes):
        if 0 < m < 5:
            raise HTTPException(422, "أقل مدة 5 دقائق (أو 0 لإيقاف الإنهاء بعدم النشاط)")
    v = {"minutes": body.minutes, "privileged_minutes": body.privileged_minutes,
         "privileged_roles": sorted({r for r in body.privileged_roles if r in known})}
    rbac.set_setting(db, auth.IDLE_KEY, v, actor)  # يُسجَّل «تغيير إعداد»
    db.commit()
    auth.forget_idle_policy()
    return get_idle_policy(actor, db)


class PrivacyIn(BaseModel):
    block_cloud_case_data: bool


@router.get("/settings/privacy")
def get_privacy(_: User = Depends(manage_system), db: Session = Depends(get_db)):
    """«لا تُرسل بيانات التحقيقات إلى خدمات سحابية» (مفعّل افتراضيًا: قانون حماية البيانات الشخصية)."""
    from marsad.engines.service import block_cloud_personal

    return {"block_cloud_case_data": block_cloud_personal(db)}


@router.put("/settings/privacy")
def put_privacy(body: PrivacyIn, actor: User = Depends(manage_system), db: Session = Depends(get_db)):
    from marsad.audit import record
    from marsad.engines.service import PRIVACY_KEY, block_cloud_personal
    from marsad.org import sensitive

    if not body.block_cloud_case_data and block_cloud_personal(db):  # رفع المنع حساس: تنبيه، وموافقة ثانية إن فُعّلت (K2)
        try:
            sensitive.gate(db, actor, "privacy.cloud_unblock", "السماح بإرسال بيانات التحقيقات إلى خدمات سحابية", {})
        except sensitive.NeedsApproval as e:
            db.commit()
            return sensitive.accepted(e)
        record(db, actor, "privacy.cloud_unblock", "setting", PRIVACY_KEY)
        sensitive.alert(db, actor, "privacy.cloud_unblock", "سمح بإرسال بيانات التحقيقات والمصادر إلى خدمات سحابية")
    rbac.set_setting(db, PRIVACY_KEY, body.block_cloud_case_data, actor)
    db.commit()
    return {"block_cloud_case_data": body.block_cloud_case_data}


# ---------- الإعدادات ----------

class FourEyesIn(BaseModel):
    enabled: bool


@router.get("/settings/four-eyes")
def get_four_eyes(_: User = Depends(manage_users), db: Session = Depends(get_db)):
    return {"enabled": bool(rbac.get_setting(db, rbac.FOUR_EYES_KEY, False)),
            "approvers": len(rbac.approvers(db, "verdicts.approve"))}


@router.put("/settings/four-eyes")
def put_four_eyes(body: FourEyesIn, actor: User = Depends(manage_users), db: Session = Depends(get_db)):
    rbac.set_setting(db, rbac.FOUR_EYES_KEY, body.enabled, actor)
    db.commit()
    return {"enabled": body.enabled}


# ---------- التخزين ----------

def _storage_view() -> dict:
    """حالة التخزين ومعها المسار المطلق الفعلي (لا «‎./data»): الجواب نفسه في «التخزين» و«أين ملفاتي؟» و«صحة النظام»."""
    from marsad.core.paths import ensure_storage

    p = ensure_storage()
    return {**storage_config.storage_status(), "data_path": str(p.root.resolve()), "backup_path": str(p.backups.resolve())}


@router.get("/storage")
def storage_status(_: User = Depends(manage_system)):
    return _storage_view()


class StorageIn(BaseModel):
    data_dir: str | None = None
    backup_dir: str | None = None
    move_data: bool = True


@router.post("/storage")
def storage_request(body: StorageIn, actor: User = Depends(manage_system), db: Session = Depends(get_db)):
    from marsad.ops import datadir  # لا قرص USB ولا مجلد مزامنة سحابية ولا مجلد شبكة لمجلد البيانات (K4)

    why = datadir.check(body.data_dir or "", "data") or datadir.check(body.backup_dir or "", "backup")
    if why:
        _fail(ValueError(why), 422)
    try:
        cfg = storage_config.request_change(data_dir=body.data_dir, backup_dir=body.backup_dir,
                                            move_data=body.move_data, requested_by=actor.email)
    except ValueError as e:
        _fail(e, 422)
    from marsad.audit import record

    record(db, actor, "storage.request", "storage", "", None, cfg["pending"])
    db.commit()
    return _storage_view()


FOLDER_PURPOSE = {
    "monitor": "صفحات الأخبار المؤرشفة (السنة-الشهر ثم المصدر) وتصدير المصادر",
    "media": "الصور والفيديو التي فحصتها",
    "audio": "التسجيلات الصوتية",
    "cases": "وثائق التحقيقات، مجلد لكل تحقيق",
    "claims": "تصدير الشائعات وClaimReview",
    "stories": "مسودات القصص بصيغة Word",
    "reports": "الموجز الصباحي والتقرير الأسبوعي وتصدير الإحصاءات",
    "tools": "الصفحات التي حفظتها قبل أن تُحذف ولقطاتها",
    "training": "جداول درجات الصفوف ونتائج التدريب المصدّرة",
    "foi": "ردود الجهات على طلبات المعلومات ومرفقاتها وتقاريرها",
    "backups": "النسخ الاحتياطية اليومية لقاعدة البيانات",
    "exports": "ملفات النقل إلى جهاز آخر",
}


def content_folders() -> list[str]:
    """مجلدات المحتوى من SUBDIRS نفسها (ذات الأسماء العربية)، فلا يغيب مجلد جديد عن «أين ملفاتي؟»."""
    from marsad.core.paths import SUBDIRS

    return [k for k, name in SUBDIRS.items() if not name.isascii()]


@router.get("/storage/folders")
def storage_folders(_: User = Depends(manage_system), db: Session = Depends(get_db)):
    """«أين ملفاتي؟»: مجلدات المحتوى بمسارها وعدد ملفاتها وحجمها، وحالة تشفير وثائق التحقيقات."""
    import os

    from marsad.cases.core import encrypt_files
    from marsad.core.paths import ensure_storage
    from marsad.storage_upgrade import pending

    paths = ensure_storage()
    rows = []
    for key in content_folders():
        purpose = FOLDER_PURPOSE.get(key, "")
        d = paths.dirs[key]
        files = size = 0
        for base, _dirs, names in os.walk(d):
            for n in names:
                try:
                    size += os.path.getsize(os.path.join(base, n))
                    files += 1
                except OSError:
                    pass
        rows.append({"key": key, "name": d.name, "purpose": purpose, "path": str(d), "files": files, "bytes": size})
    from marsad import backups

    auto = sorted({x[6:] for p in backups.packages(db) if (p.get("schedule") or {}).get("kind", "manual") != "manual"
                   for x in p.get("items", []) if x.startswith("files:")})
    return {"root": str(paths.root), "folders": rows, "encrypt_case_files": encrypt_files(db), "reorganizing": pending(db),
            "auto_backed_up": auto}


class CaseEncryptionIn(BaseModel):
    on: bool


@router.put("/storage/case-encryption")
def storage_case_encryption(body: CaseEncryptionIn, actor: User = Depends(manage_system), db: Session = Depends(get_db)):
    """تشفير ملفات وثائق التحقيقات على القرص أو إبقاؤها مقروءة من ويندوز. يحوّل الملفات الموجودة كلها."""
    from marsad.audit import record
    from marsad.storage_upgrade import set_case_encryption

    try:
        n = set_case_encryption(db, body.on)
    except Exception as e:  # noqa: BLE001
        db.rollback()
        raise HTTPException(422, f"تعذّر تحويل الملفات: {e}") from None
    record(db, actor, "storage.case_encryption", "storage", "", None, {"on": body.on, "converted": n})
    db.commit()
    return {"encrypt_case_files": body.on, "converted": n}


# ---------- باقات النسخ الاحتياطي ----------

class PackageIn(BaseModel):
    name: str
    items: list[str]
    dest: str
    schedule: dict = {}
    keep: int = 7
    encrypt: bool = False
    passphrase: str | None = None


def _bk_err(e: Exception) -> HTTPException:
    return HTTPException(422, str(e))


@router.get("/backup/catalog")
def backup_catalog(_: User = Depends(manage_system), db: Session = Depends(get_db)):
    from marsad import backups

    return backups.catalog(db)


@router.get("/backup/packages")
def backup_packages(_: User = Depends(manage_system), db: Session = Depends(get_db)):
    from marsad import backups

    return [backups.public(p) for p in backups.packages(db)]


@router.get("/backup/health")
def backup_health(_: User = Depends(manage_system), db: Session = Depends(get_db)):
    """بطاقة صحة النسخ: آخر نسخة لكل باقة، التشفير، آخر اختبار استرداد، وتنبيه النسخة غير المشفّرة."""
    from marsad import backups

    return backups.health(db)


class RevealIn(BaseModel):
    password: str = Field(max_length=1024)


@router.post("/backup/packages/{pid}/passphrase")
def backup_reveal(pid: str, body: RevealIn, actor: User = Depends(manage_system), db: Session = Depends(get_db)):
    """يعرض عبارة مرور الباقة بعد كلمة مرور المدير، ليحفظها خارج الجهاز. يُسجَّل في سجل العمليات."""
    from marsad import backups
    from marsad.audit import record

    try:
        auth._ph.verify(actor.password_hash or "", body.password)
    except Exception:  # noqa: BLE001
        raise HTTPException(403, "كلمة المرور غير صحيحة") from None
    try:
        pp = backups.reveal_passphrase(db, pid)
    except backups.BackupError as e:
        raise _bk_err(e) from None
    record(db, actor, "backup.passphrase_reveal", "backup", pid)
    db.commit()
    return {"passphrase": pp, "note": "احفظها في مكان آمن خارج هذا الجهاز (ورقة في خزانة، أو مدير كلمات مرور). بدونها لا تُفتح النسخ على جهاز آخر."}


@router.post("/backup/packages/{pid}/test")
def backup_test(pid: str, actor: User = Depends(manage_system), db: Session = Depends(get_db)):
    """«اختبر الاسترداد»: يفتح آخر نسخة ويقرأ كل ما فيها دون أن يغيّر شيئًا."""
    from marsad import backups
    from marsad.audit import record

    try:
        r = backups.restore_test(db, pid)
    except backups.BackupError as e:
        record(db, actor, "backup.test", "backup", pid, None, {"ok": False, "reason": str(e)})
        db.commit()
        raise _bk_err(e) from None
    record(db, actor, "backup.test", "backup", pid, None, {"ok": r["ok"], "rows": r["rows"]})
    db.commit()
    return r


@router.post("/backup/packages")
def backup_create(body: PackageIn, actor: User = Depends(manage_system), db: Session = Depends(get_db)):
    from marsad import backups
    from marsad.audit import record

    try:
        p = backups.upsert(db, body.model_dump(), None, actor)
    except backups.BackupError as e:
        raise _bk_err(e) from None
    record(db, actor, "backup.package_create", "backup", p["id"], None, backups.public(p))
    db.commit()
    return backups.public(p)


@router.put("/backup/packages/{pid}")
def backup_update(pid: str, body: PackageIn, actor: User = Depends(manage_system), db: Session = Depends(get_db)):
    from marsad import backups
    from marsad.audit import record

    try:
        p = backups.upsert(db, body.model_dump(), pid, actor)
    except backups.BackupError as e:
        raise _bk_err(e) from None
    record(db, actor, "backup.package_update", "backup", pid, None, backups.public(p))
    db.commit()
    return backups.public(p)


@router.delete("/backup/packages/{pid}")
def backup_delete(pid: str, actor: User = Depends(manage_system), db: Session = Depends(get_db)):
    from marsad import backups
    from marsad.audit import record

    try:
        backups.remove(db, pid, actor)
    except backups.BackupError as e:
        raise _bk_err(e) from None
    record(db, actor, "backup.package_delete", "backup", pid)
    db.commit()
    return {"ok": True}


@router.post("/backup/packages/{pid}/run")
def backup_run(pid: str, tasks: BackgroundTasks, actor: User = Depends(manage_system), db: Session = Depends(get_db)):
    """تشغيل الباقة الآن في الخلفية؛ الواجهة تتابع حالتها من قائمة الباقات."""
    from marsad import backups
    from marsad.audit import record

    pkg = next((p for p in backups.packages(db) if p["id"] == pid), None)
    if pkg is None:
        raise HTTPException(404, "الباقة غير موجودة")
    if pkg.get("last_status") == "running" and not backups.is_stale(pkg):
        raise HTTPException(409, "الباقة تعمل الآن")
    record(db, actor, "backup.run", "backup", pid, None, {"name": pkg["name"]})
    # «تعمل الآن» قبل الرد، فتتابعها الواجهة حتى تنتهي مهما تأخر بدء العمل في الخلفية
    now_s = datetime.now().astimezone().isoformat()
    backups._set_status(db, pid, last_status="running", last_started_at=now_s, last_beat_at=now_s)

    def job() -> None:
        s = next(get_db())
        try:
            backups.run_package(s, pid)
        finally:
            s.close()

    tasks.add_task(job)
    return {"started": True}


class FolderIn(BaseModel):
    folder: str


@router.post("/backup/list")
def backup_list(body: FolderIn, _: User = Depends(manage_system)):
    from marsad import backups

    try:
        return backups.list_backups(body.folder)
    except backups.BackupError as e:
        raise _bk_err(e) from None


class InspectIn(BaseModel):
    path: str
    passphrase: str | None = None


@router.post("/backup/inspect")
def backup_inspect(body: InspectIn, _: User = Depends(manage_system), db: Session = Depends(get_db)):
    from marsad import backups

    known = None if body.passphrase else backups.known_passphrase(db, body.path)  # نسخة باقة على هذا الجهاز
    try:
        return {**backups.inspect(body.path, body.passphrase or known), "passphrase_known": bool(known)}
    except backups.BackupError as e:
        raise _bk_err(e) from None


class SelectiveRestoreIn(BaseModel):
    path: str
    items: list[str]
    mode: str = "merge"
    passphrase: str | None = None


@router.post("/backup/restore")
def backup_restore(body: SelectiveRestoreIn, actor: User = Depends(manage_system), db: Session = Depends(get_db)):
    from marsad import backups
    from marsad.audit import record
    from marsad.db import get_engine

    passphrase = body.passphrase or backups.known_passphrase(db, body.path)
    db.close()  # الاسترداد يكتب بمحرك مستقل؛ لا نُبقي قراءة مفتوحة (SQLite)
    try:
        r = backups.restore(get_engine(), body.path, body.items, body.mode, passphrase)
    except backups.BackupError as e:
        raise _bk_err(e) from None
    s = next(get_db())
    try:
        record(s, actor, "backup.restore", "backup", Path(body.path).name, None,
               {"items": body.items, "mode": body.mode, "files": r["files"], "safety_backup": r["safety_backup"]})
        s.commit()
    finally:
        s.close()
    added = sum(t["added"] for t in r["tables"].values())
    updated = sum(t["updated"] for t in r["tables"].values())
    removed = sum(t["removed"] for t in r["tables"].values())
    skipped = sum(t["skipped"] for t in r["tables"].values())
    return {**r, "summary": {"added": added, "updated": updated, "removed": removed, "skipped": skipped, "files": r["files"]}}


@router.delete("/storage/pending")
def storage_cancel(actor: User = Depends(manage_system), db: Session = Depends(get_db)):
    storage_config.cancel_pending()
    from marsad.audit import record

    record(db, actor, "storage.cancel", "storage")
    db.commit()
    return _storage_view()


# ---------- سجل التدقيق ----------

def _audit_rows(db: Session, actor_id, action, start, end, limit):
    from marsad import audit_view
    from marsad.core import exports

    try:
        return audit_view.query(db, actor_id=actor_id, action=action or None, start=start, end=end, limit=limit,
                                tz=exports.context(db).tz)
    except ValueError as e:
        raise HTTPException(422, str(e) if "الفترة" in str(e) else "صيغة التاريخ غير صحيحة") from None


@router.get("/audit")
def audit(limit: int = 200, actor_id: int | None = None, action: str = "", start: str | None = None, end: str | None = None,
          _: User = Depends(require("audit.view")), db: Session = Depends(get_db)):
    """سجل العمليات بلغة مفهومة: اسم العملية ومن فعلها وعلى ماذا، والتفاصيل مفتاحًا وقيمة. تصفية بالشخص والنوع والفترة."""
    from marsad import audit_view

    return audit_view.view(db, _audit_rows(db, actor_id, action, start, end, min(limit, 1000)))


@router.get("/audit/meta")
def audit_meta(_: User = Depends(require("audit.view")), db: Session = Depends(get_db)):
    from marsad import audit_view

    return audit_view.meta(db)


@router.get("/audit/export")
def audit_export(fmt: str = "xlsx", actor_id: int | None = None, action: str = "", start: str | None = None, end: str | None = None,
                 user: User = Depends(require("audit.view", "data.export")), db: Session = Depends(get_db)):
    from marsad import audit_view
    from marsad.core import exports

    if fmt not in ("xlsx", "csv", "print", "text"):
        raise HTTPException(422, "صيغة غير معروفة")
    rows = audit_view.view(db, _audit_rows(db, actor_id, action, start, end, 5000))
    out = [{"at": datetime.fromisoformat(r["at"]), "actor": r["actor"], "action": r["action_ar"], "target": r["target"],
            "details": "؛ ".join(f"{d['label']}: {d['before'] + ' ← ' if d['before'] not in (None, '—') else ''}{d['after'] or ''}"
                                 for d in r["details"]), "ip": r["ip"]} for r in rows]
    t = exports.Table("سجل العمليات", [("at", "الوقت"), ("actor", "من"), ("action", "العملية"), ("target", "على ماذا"),
                                       ("details", "التفاصيل"), ("ip", "عنوان الجهاز")], out)
    return exports.respond(t, fmt, exports.context(db), key="reports", label="سجل العمليات", title="سجل العمليات",
                           save=fmt not in ("print", "text"))


# ---------- ملف النقل ----------

class TransferIn(BaseModel):
    passphrase: str = Field(max_length=1024)


@router.post("/transfer/export")
def transfer_export(body: TransferIn, actor: User = Depends(require("system.manage")), db: Session = Depends(get_db)):
    """ملف واحد بكل البيانات والملفات، محمي بعبارة مرور، لنقل النسخة إلى خادم أو جهاز آخر."""
    from datetime import datetime as _dt

    from marsad import transfer
    from marsad.core.paths import ensure_storage
    from marsad.db import get_engine

    name = f"marsad-{_dt.now().strftime('%Y%m%d-%H%M%S')}.marsad"
    out = ensure_storage().exports / name
    transfer.prune_exports()
    try:
        m = transfer.export_bundle(get_engine(), out, body.passphrase)
    except transfer.TransferError as e:
        raise HTTPException(422, str(e)) from None
    from marsad.audit import record

    record(db, actor, "transfer.export", "file", name, after={"tables": sum(m["tables"].values()), "files": m["files"]})
    from marsad.org import sensitive

    record(db, actor, "export.large", "file", name, None, {"what": "نقل البرنامج", "count": sum(m["tables"].values())})
    sensitive.alert(db, actor, "export.large", f"صدّر حزمة نقل البرنامج كاملة ({sum(m['tables'].values())} سجلًا)")
    db.commit()
    return {"name": name, "path": str(out), "size": out.stat().st_size, "records": sum(m["tables"].values()), "files": m["files"],
            "encrypted": True, "expires_hours": transfer.EXPORT_TTL_HOURS,
            "note": "الملف كله مشفّر بعبارة المرور. يُحذف من الخادم بعد تنزيله، أو بعد 24 ساعة إن لم يُنزَّل."}


@router.get("/transfer/{name}")
def transfer_download(name: str, actor: User = Depends(require("system.manage")), db: Session = Depends(get_db)):
    """ينزّل ملف النقل ثم يحذفه من الخادم (لا تبقى نسخة كاملة من البيانات في مجلد «ملفات النقل»)."""
    import re

    from fastapi.responses import FileResponse
    from starlette.background import BackgroundTask

    from marsad.core.paths import ensure_storage

    if not re.fullmatch(r"marsad-\d{8}-\d{6}\.marsad", name):
        raise HTTPException(404, "غير موجود")
    p = ensure_storage().exports / name
    if not p.exists():
        raise HTTPException(404, "حُذف ملف النقل من الخادم بعد تنزيله أو بعد مرور 24 ساعة. أنشئ ملفًا جديدًا.")
    from marsad.audit import record

    record(db, actor, "transfer.download", "file", name)
    db.commit()
    return FileResponse(p, filename=name, media_type="application/octet-stream",
                        headers={"X-Content-Type-Options": "nosniff", "X-Marsad-Note": "deleted-after-download"},
                        background=BackgroundTask(lambda: p.unlink(missing_ok=True)))


# ---------- النسخ الاحتياطي والاستعادة ----------

@router.get("/backups")
def backups(_: User = Depends(require("system.manage"))):
    from marsad.transfer import list_backups

    return [{"name": p.name, "size": p.stat().st_size, "at": datetime.fromtimestamp(p.stat().st_mtime).isoformat()} for p in list_backups()]


@router.post("/backups")
def backup_now(actor: User = Depends(require("system.manage")), db: Session = Depends(get_db)):
    from marsad.audit import record
    from marsad.db import get_engine
    from marsad.transfer import backup_now as _b

    p = _b(get_engine())
    record(db, actor, "backup.create", "file", p.name)
    db.commit()
    return {"name": p.name, "size": p.stat().st_size}


class RestoreIn(BaseModel):
    name: str
    confirm: str


@router.post("/backups/restore")
def restore(body: RestoreIn, actor: User = Depends(require("system.manage")), db: Session = Depends(get_db)):
    """يستبدل كل البيانات الحالية بالنسخة المختارة. يتطلب كتابة «استعادة» تأكيدًا، ويأخذ نسخة من الحال الحالي أولًا."""
    from marsad.db import get_engine
    from marsad.transfer import TransferError, backup_now as _b, list_backups, restore_backup

    if body.confirm.strip() != "استعادة":
        raise HTTPException(422, "اكتب «استعادة» للتأكيد")
    match = [p for p in list_backups() if p.name == body.name]
    if not match:
        raise HTTPException(404, "النسخة غير موجودة")
    db.close()
    safety = _b(get_engine())  # لا يضيع الحال الحالي إن كانت الاستعادة خطأ
    try:
        r = restore_backup(get_engine(), match[0])
    except TransferError as e:
        raise HTTPException(422, str(e)) from None
    from marsad.db import get_db as _g

    s = next(_g())
    from marsad.audit import record

    record(s, None, "backup.restore", "file", body.name, after={"by": actor.email, "safety_copy": safety.name})
    s.commit()
    s.close()
    return {"restored": body.name, "records": sum(r["tables"].values()), "safety_copy": safety.name,
            "note": "استُعيدت البيانات. سجّل الدخول من جديد إن طُلب منك."}


# ---------- صحة النظام ----------

@router.get("/system-health")
def system_health(_: User = Depends(manage_system), db: Session = Depends(get_db)):
    """للمدير: حجم القاعدة وأكبر فهارسها، تأخر الطابور، أبطأ الطلبات خلال 24 ساعة، نبضة العامل، والمساحة الحرة."""
    import shutil
    from datetime import timezone

    from sqlalchemy import text as _t

    from marsad.core.paths import ensure_storage
    from marsad.core.security_mw import slowest
    from marsad.db import get_engine
    from marsad.models import SystemSetting
    from marsad.tasks import HEARTBEAT_KEY

    eng = get_engine()
    out: dict = {"dialect": eng.dialect.name, "db_bytes": None, "indexes": [], "tables": [], "queue": None}
    try:
        if eng.dialect.name == "postgresql":
            out["db_bytes"] = db.execute(_t("SELECT pg_database_size(current_database())")).scalar()
            out["indexes"] = [{"name": n, "table": t, "bytes": b} for n, t, b in db.execute(_t(
                "SELECT indexrelname, relname, pg_relation_size(indexrelid) FROM pg_stat_user_indexes "
                "ORDER BY 3 DESC LIMIT 10"))]
            out["tables"] = [{"name": n, "bytes": b} for n, b in db.execute(_t(
                "SELECT relname, pg_total_relation_size(relid) FROM pg_stat_user_tables ORDER BY 2 DESC LIMIT 10"))]
            if db.execute(_t("SELECT to_regclass('procrastinate_jobs')")).scalar():
                row = db.execute(_t("SELECT count(*), min(scheduled_at), min(e.at) FROM procrastinate_jobs j "
                                    "LEFT JOIN LATERAL (SELECT min(at) AS at FROM procrastinate_events WHERE job_id = j.id) e ON true "
                                    "WHERE j.status = 'todo'")).first()
                oldest = row[2] if row else None
                out["queue"] = {"waiting": row[0] if row else 0,
                                "oldest_wait_s": int((datetime.now(timezone.utc) - oldest).total_seconds()) if oldest else 0}
        else:
            from pathlib import Path as _P

            f = eng.url.database
            out["db_bytes"] = _P(f).stat().st_size if f and _P(f).exists() else None
    except Exception as e:  # noqa: BLE001 — صفحة تشخيص: لا تفشل كلها لأن رقمًا واحدًا تعذّر
        out["error"] = str(e)[:200]
        db.rollback()
    hb = db.get(SystemSetting, HEARTBEAT_KEY)
    out["worker_heartbeat"] = hb.value if hb else None
    if hb and hb.value:
        try:
            out["worker_age_s"] = int((datetime.now(timezone.utc) - datetime.fromisoformat(hb.value)).total_seconds())
        except ValueError:
            out["worker_age_s"] = None
    p = ensure_storage()
    disks = []
    for label, where in (("مجلد البيانات", p.root), ("مجلد النسخ الاحتياطي", p.backups)):
        try:
            u = shutil.disk_usage(where)
            disks.append({"label": label, "path": str(where), "free": u.free, "total": u.total})
        except OSError:
            disks.append({"label": label, "path": str(where), "free": None, "total": None})
    out["disks"] = disks
    out["slowest"] = slowest()
    from marsad import health

    out.update(health.signals(db, out))  # الطوابير، العالق، الذاكرة، النمو، البحث، اختبار الاسترداد، والتنبيهات
    return out
