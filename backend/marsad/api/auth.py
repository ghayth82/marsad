from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from marsad import features
from marsad import preferences as prefs
from marsad.api.deps import SESSION_COOKIE, client_ip, current_user
from marsad.auth import service as auth
from marsad.config import get_settings
from marsad.db import get_db
from marsad.models import Role, User
from marsad.rbac import service as rbac
from marsad.rbac.permissions import PERMISSIONS

router = APIRouter(prefix="/api", tags=["auth"])


def _set_cookie(resp: Response, token: str) -> None:
    s = get_settings()
    resp.set_cookie(SESSION_COOKIE, token, httponly=True, samesite="lax", secure=s.cookie_secure,
                    max_age=s.session_hours * 3600, path="/")


def me_payload(db: Session, user: User) -> dict:
    return {
        "id": user.id, "email": user.email, "full_name": user.full_name,
        "totp_enabled": user.totp_enabled,
        "totp_required": auth.is_required(db, user),
        "access": {**rbac.explain(user), **features.access_extra(db)},  # المزايا المطفأة (E5): تختفي من القائمة والمسارات
        "preferences": prefs.effective_preferences(db, user),
        "permission_labels": {k: v["ar"] for k, v in PERMISSIONS.items()},
    }


# ---------- أول تشغيل ----------

class SetupIn(BaseModel):
    email: str = Field(max_length=255)
    full_name: str = Field("", max_length=200)
    password: str = Field(max_length=1024)
    setup_code: str = Field("", max_length=64)


import threading  # noqa: E402

_SETUP_LOCK = threading.Lock()
SETUP_CLAIM = "setup.claimed"


@router.get("/setup")
def setup_status(request: Request, db: Session = Depends(get_db)):
    """حالة البدء دون خطأ: هل يحتاج البرنامج إعدادًا، وهل في المتصفح جلسة صالحة (فلا تطلب الواجهة /api/me لتتلقى 401)."""
    from marsad.api.deps import SESSION_COOKIE, user_from_session

    from marsad.auth import setup_code

    needs = db.scalar(select(func.count(User.id))) == 0
    return {"needs_setup": needs, "mode": get_settings().mode,
            "setup_code_required": needs and setup_code.required(),
            "signed_in": user_from_session(db, request.cookies.get(SESSION_COOKIE)) is not None}


@router.post("/setup")
def setup(body: SetupIn, request: Request, response: Response, db: Session = Depends(get_db)):
    from sqlalchemy.exc import IntegrityError, OperationalError

    from marsad.auth import setup_code
    from marsad.db import utcnow
    from marsad.models import SystemSetting

    # على الخادم: رمز الإعداد الذي طبعه التثبيت وسجل الحاوية؛ على الجهاز: من الجهاز نفسه فقط
    err = setup_code.check(body.setup_code, client_ip(request))
    if err:
        from marsad.audit import record

        record(db, None, "setup.code_rejected", "ip", client_ip(request), ip=client_ip(request))
        db.commit()
        raise HTTPException(403, err)
    with _SETUP_LOCK:  # طلبان متزامنان في العملية نفسها: الثاني ينتظر ثم يجد المدير
        if db.scalar(select(func.count(User.id))) > 0:
            raise HTTPException(409, "البرنامج مُعدّ مسبقًا")
        # حجز الإعداد في القاعدة نفسها (مفتاح فريد): من عمليتين أو خادمين لا يُنشأ مديران
        import time as _time

        for attempt in range(5):
            try:
                db.add(SystemSetting(key=SETUP_CLAIM, value=utcnow().isoformat()))
                db.flush()
                break
            except IntegrityError:
                db.rollback()
                raise HTTPException(409, "البرنامج مُعدّ مسبقًا") from None
            except OperationalError:  # SQLite مشغول بكتابة أخرى لحظة البدء: ليس «مُعدّ مسبقًا»؛ يُعاد بعد لحظة
                db.rollback()
                if attempt == 4:
                    raise
                _time.sleep(0.2 * (attempt + 1))
                if db.scalar(select(func.count(User.id))) > 0:
                    raise HTTPException(409, "البرنامج مُعدّ مسبقًا") from None
        if db.scalar(select(func.count(User.id))) > 0:
            db.rollback()
            raise HTTPException(409, "البرنامج مُعدّ مسبقًا")
        return _setup_admin(body, request, response, db)


def _setup_admin(body: "SetupIn", request: Request, response: Response, db: Session):
    rbac.seed_builtin_roles(db)
    try:
        user = User(email=auth.normalize_email(body.email), full_name=body.full_name,
                    password_hash=auth.hash_password(body.password))
    except auth.AuthError as e:
        raise HTTPException(400, str(e)) from None
    db.add(user)
    db.flush()
    rbac.assign_role(db, None, user, db.scalar(select(Role).where(Role.key == "admin")))
    # تثبيت جديد: «العينان الأربع» مفعّلة افتراضيًا، ويستطيع المدير إيقافها من الإدارة.
    # ما دام المدير وحده من يعتمد، يُسمح له باعتماد عمله مع تحذير صريح (rbac.check_can_approve).
    if rbac.get_setting(db, rbac.FOUR_EYES_KEY) is None:
        rbac.set_setting(db, rbac.FOUR_EYES_KEY, True, None)
    # نسخة الخادم (مفتوحة للفريق وقد تكون على الإنترنت): التحقق بخطوتين إلزامي للمدير والمحرّر من البداية (r6 #2)،
    # ويغيّره المدير من «التحقق بخطوتين الإلزامي». نسخة الجهاز تبقى اختيارية.
    from marsad.auth import setup_code as _sc

    if _sc.required() and rbac.get_setting(db, auth.REQUIRE_2FA_KEY) is None:
        rbac.set_setting(db, auth.REQUIRE_2FA_KEY, ["admin", "editor"], None)
    token = auth.create_session(db, user, client_ip(request), request.headers.get("user-agent", ""))
    from marsad.desk import vault

    vault.on_password(db, user, body.password, token)
    db.commit()
    from marsad.auth import setup_code

    setup_code.consume()
    _set_cookie(response, token)
    return me_payload(db, user)


# ---------- الدخول والخروج ----------

class LoginIn(BaseModel):
    email: str = Field(max_length=255)
    password: str = Field(max_length=1024)
    totp: str | None = Field(None, max_length=12)


@router.post("/auth/login")
def login(body: LoginIn, request: Request, response: Response, db: Session = Depends(get_db)):
    try:
        user = auth.authenticate(db, body.email, body.password, body.totp, client_ip(request))
    except auth.AuthError as e:
        raise HTTPException(401, str(e)) from None
    token = auth.create_session(db, user, client_ip(request), request.headers.get("user-agent", ""), notify_new_device=True)
    from marsad.desk import vault

    vault.on_password(db, user, body.password, token)  # يفتح دفتر المصادر في هذه الجلسة
    db.commit()
    _set_cookie(response, token)
    return me_payload(db, user)


@router.post("/auth/logout")
def logout(request: Request, response: Response, db: Session = Depends(get_db)):
    who = auth.user_from_session(db, request.cookies.get(SESSION_COOKIE))
    if who is not None:
        from marsad.api.presence import forget

        forget(who.id)
    auth.end_session(db, request.cookies.get(SESSION_COOKIE))
    db.commit()
    response.delete_cookie(SESSION_COOKIE, path="/")
    return {"ok": True}


@router.post("/auth/active")
def still_active(request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """الواجهة تبلغ أن المستخدم يعمل (كتب أو ضغط) مرة كل دقيقة على الأكثر؛ الجلسة لا تنتهي ما دام يعمل."""
    auth.touch_session(db, request.cookies.get(SESSION_COOKIE))
    db.commit()
    return {"ok": True, "idle_minutes": auth.idle_minutes(db, user)}


@router.get("/me")
def me(request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    auth.touch_session(db, request.cookies.get(SESSION_COOKIE))
    db.commit()
    return me_payload(db, user)


class PasswordIn(BaseModel):
    old: str = Field(max_length=1024)
    new: str = Field(max_length=1024)


@router.post("/me/password")
def change_password(body: PasswordIn, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """تغيير كلمة المرور ينهي الجلسات على الأجهزة الأخرى، ويُبقي هذه الجلسة."""
    try:
        n = auth.change_password(db, user, body.old, body.new, keep_token=request.cookies.get(SESSION_COOKIE))
    except auth.AuthError as e:
        raise HTTPException(400, str(e)) from None
    db.commit()
    return {"ok": True, "other_sessions_ended": n}


class TotpStartIn(BaseModel):
    password: str | None = Field(None, max_length=1024)
    code: str | None = Field(None, max_length=12)


@router.post("/me/totp/start")
def totp_start(body: TotpStartIn | None = None, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """ربط تطبيق المصادقة. إن كان مفعّلًا: إعادة الربط تحتاج كلمة المرور ورمز التطبيق الحالي، والقديم يبقى حتى التأكيد."""
    body = body or TotpStartIn()
    try:
        uri = auth.start_totp(user, body.password, body.code)
    except auth.AuthError as e:
        raise HTTPException(403, str(e)) from None
    db.commit()
    return {"otpauth_uri": uri}


class CodeIn(BaseModel):
    code: str = Field(max_length=12)


class TotpOffIn(BaseModel):
    password: str = Field(max_length=1024)
    code: str = Field(max_length=12)


@router.post("/me/totp/disable")
def totp_disable(body: TotpOffIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    try:
        auth.disable_own_totp(db, user, body.password, body.code)
    except auth.AuthError as e:
        raise HTTPException(403, str(e)) from None
    db.commit()
    return me_payload(db, user)


# ---------- الجلسات والأجهزة، وسجل الأمان ----------

@router.get("/me/sessions")
def my_sessions(request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return auth.sessions_of(db, user, request.cookies.get(SESSION_COOKIE))


@router.delete("/me/sessions/{sid}")
def end_my_session(sid: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if not auth.end_session_by_id(db, user, sid):
        raise HTTPException(404, "هذه الجلسة غير موجودة أو انتهت.")
    db.commit()
    return {"ok": True}


@router.post("/me/sessions/end-others")
def end_other_sessions(request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    n = auth.end_other_sessions(db, user, request.cookies.get(SESSION_COOKIE))
    db.commit()
    return {"ended": n}


SECURITY_ACTIONS = ("login.success", "login.failed", "login.totp_failed", "login.lockout", "login.account_slowed", "login.new_device",
                    "totp.enabled", "totp.disabled", "totp.rebound", "password.changed", "user.password_reset", "invite.accepted",
                    "session.ended", "session.ended_others",
                    "vault.recovery_code", "vault.recovered", "vault.start_over")


@router.get("/me/security-log")
def my_security_log(limit: int = 100, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """سجل الأمان الخاص بي: الدخول ومحاولاته، التحقق بخطوتين، كلمة المرور، الجلسات، رموز الإرسال، ومفتاح الدفتر."""
    from marsad import audit_view
    from marsad.models import AuditLog

    from sqlalchemy import and_, or_

    rows = db.scalars(select(AuditLog).where(or_(and_(AuditLog.target_type == "user", AuditLog.target_id == str(user.id),
                                                      AuditLog.action.in_(SECURITY_ACTIONS)),
                                                 and_(AuditLog.actor_id == user.id,
                                                      AuditLog.action.in_(("share.token.create", "share.token.revoke")))))
                      .order_by(AuditLog.id.desc()).limit(max(1, min(limit, 500))))
    return [{"at": r.at.isoformat(), "action": r.action,
             "action_ar": audit_view.ACTIONS.get(r.action, r.action), "ip": r.ip,
             "by_me": r.actor_id == user.id, "details": r.after or {}} for r in rows]


@router.post("/me/totp/confirm")
def totp_confirm(body: CodeIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    try:
        auth.confirm_totp(db, user, body.code)
    except auth.AuthError as e:
        raise HTTPException(400, str(e)) from None
    db.commit()
    return {"ok": True}


class AcceptIn(BaseModel):
    token: str = Field(max_length=128)
    password: str = Field(max_length=1024)
    full_name: str = Field("", max_length=200)
    totp: str | None = Field(None, max_length=12)


class InviteInfoIn(BaseModel):
    token: str = Field(max_length=128)


@router.post("/invite/info")
def invite_info(body: InviteInfoIn, db: Session = Depends(get_db)):
    """هل الدعوة لمتدرّب (تدريب فقط)؟ صفحة القبول تقول له إن اسمه يظهر في الشهادة وقوائم الصف، ولغيره لا.
    لا يكشف شيئًا آخر عن الحساب، والرابط غير الصالح يُعامل كدعوة عادية."""
    from marsad.auth.service import _hash_token
    from marsad.db import utcnow
    from marsad.models import Invite
    from marsad.rbac.service import effective_permissions

    inv = db.scalar(select(Invite).where(Invite.token_hash == _hash_token(body.token)))
    user = db.get(User, inv.user_id) if inv is not None and inv.used_at is None and inv.expires_at > utcnow() else None
    if user is None:
        return {"learner": False}
    perms = effective_permissions(user)
    newsroom = {"monitor.view", "sources.view", "claims.create", "verdicts.propose", "verdicts.approve", "labs.use", "cases.create",
                "users.manage", "stats.view", "ratings.view"}
    # الاسم الذي كتبه المدير في الدعوة يُملأ في الخانة (r2 P3-2)؛ يراه حامل رابط الدعوة وحده، وهو صاحب الحساب
    return {"learner": bool(perms & {"training.participate", "classes.teach"}) and not (perms & newsroom), "full_name": user.full_name or ""}


@router.post("/invite/accept")
def accept_invite(body: AcceptIn, request: Request, response: Response, db: Session = Depends(get_db)):
    try:
        user = auth.accept_invite(db, body.token, body.password, body.totp)
    except auth.AuthError as e:
        raise HTTPException(400, str(e)) from None
    from marsad.text import clean_input

    name = " ".join(clean_input(body.full_name).split())
    if name:
        user.full_name = name  # الاسم الكامل كما يريد أن يظهر (في الشهادة وقوائم الصف)
    token = auth.create_session(db, user, client_ip(request), request.headers.get("user-agent", ""))
    from marsad.desk import vault

    vault.on_password(db, user, body.password, token)
    db.commit()
    _set_cookie(response, token)
    return me_payload(db, user)


class NameIn(BaseModel):
    full_name: str = Field(max_length=200)


@router.put("/me/name")
def set_name(body: NameIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """يعدّل المستخدم اسمه الظاهر بنفسه (في الشهادة وقوائم الصف وسجل العمل)."""
    from marsad.audit import record
    from marsad.text import clean_input

    name = " ".join(clean_input(body.full_name).split())
    if len(name) < 2:
        raise HTTPException(422, "اكتب اسمك الكامل")
    if name != user.full_name:
        record(db, user, "user.rename", "user", str(user.id), {"full_name": user.full_name or ""}, {"full_name": name})
    user.full_name = name
    db.commit()
    return me_payload(db, user)


@router.get("/me/getting-started")
def getting_started(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """خطوات «ابدأ من هنا»: ما فعله هذا المستخدم نفسه، لا ما فعله غيره في البرنامج."""
    from marsad.models import AuditLog
    from marsad.models.claims import Claim
    from marsad.models.labs import MediaFile

    p = prefs.effective_preferences(db, user)
    return {"sources": db.scalar(select(func.count(AuditLog.id)).where(AuditLog.actor_id == user.id,
                                                                       AuditLog.action == "source.create")) or 0,
            "items": 1 if p.get("first_item_read") else 0,
            "claims": db.scalar(select(func.count(Claim.id)).where(Claim.created_by == user.id)) or 0,
            "media": db.scalar(select(func.count(MediaFile.id)).where(MediaFile.uploaded_by == user.id)) or 0}


# ---------- تنبيهاتي ----------

@router.get("/me/notifications")
def my_notifications(all: bool = True, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """تنبيهات هذا المستخدم وحده: الموجّهة إليه، والعامة التي تخص صلاحياته. كل تنبيه برابط يُفتح لا بمسار خام."""
    from marsad import notifications as notes

    return notes.listing(db, user, unread_only=not all)


@router.post("/me/notifications/{nid}/read")
def read_my_notification(nid: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    from marsad import notifications as notes

    if not notes.mark_read(db, user, nid):
        raise HTTPException(404, "هذا التنبيه غير موجود أو ليس لك.")
    db.commit()
    return {"ok": True}


@router.post("/me/notifications/read-all")
def read_all_notifications(user: User = Depends(current_user), db: Session = Depends(get_db)):
    from marsad import notifications as notes

    n = notes.mark_all_read(db, user)
    db.commit()
    return {"ok": True, "count": n}


# ---------- تفضيلاتي ----------

@router.get("/me/preferences")
def get_prefs(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return prefs.effective_preferences(db, user)


@router.patch("/me/preferences")
def patch_prefs(changes: dict, user: User = Depends(current_user), db: Session = Depends(get_db)):
    with prefs.user_lock(db, user.id):
        try:
            out = prefs.update_preferences(db, user, changes)
        except ValueError as e:
            raise HTTPException(422, str(e)) from None
        db.commit()
    return out


@router.delete("/me/preferences")
def reset_prefs(user: User = Depends(current_user), db: Session = Depends(get_db)):
    with prefs.user_lock(db, user.id):
        out = prefs.reset_preferences(db, user)
        db.commit()
    return out
