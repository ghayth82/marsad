from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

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
        "access": rbac.explain(user),
        "preferences": prefs.effective_preferences(db, user),
        "permission_labels": {k: v["ar"] for k, v in PERMISSIONS.items()},
    }


# ---------- أول تشغيل ----------

class SetupIn(BaseModel):
    email: str
    full_name: str = ""
    password: str


import threading  # noqa: E402

_SETUP_LOCK = threading.Lock()
SETUP_CLAIM = "setup.claimed"


@router.get("/setup")
def setup_status(request: Request, db: Session = Depends(get_db)):
    """حالة البدء دون خطأ: هل يحتاج البرنامج إعدادًا، وهل في المتصفح جلسة صالحة (فلا تطلب الواجهة /api/me لتتلقى 401)."""
    from marsad.api.deps import SESSION_COOKIE, user_from_session

    return {"needs_setup": db.scalar(select(func.count(User.id))) == 0, "mode": get_settings().mode,
            "signed_in": user_from_session(db, request.cookies.get(SESSION_COOKIE)) is not None}


@router.post("/setup")
def setup(body: SetupIn, request: Request, response: Response, db: Session = Depends(get_db)):
    from sqlalchemy.exc import IntegrityError, OperationalError

    from marsad.db import utcnow
    from marsad.models import SystemSetting

    with _SETUP_LOCK:  # طلبان متزامنان في العملية نفسها: الثاني ينتظر ثم يجد المدير
        if db.scalar(select(func.count(User.id))) > 0:
            raise HTTPException(409, "البرنامج مُعدّ مسبقًا")
        # حجز الإعداد في القاعدة نفسها (مفتاح فريد): من عمليتين أو خادمين لا يُنشأ مديران
        try:
            db.add(SystemSetting(key=SETUP_CLAIM, value=utcnow().isoformat()))
            db.flush()
        except (IntegrityError, OperationalError):
            db.rollback()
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
    token = auth.create_session(db, user, client_ip(request), request.headers.get("user-agent", ""))
    db.commit()
    _set_cookie(response, token)
    return me_payload(db, user)


# ---------- الدخول والخروج ----------

class LoginIn(BaseModel):
    email: str
    password: str
    totp: str | None = None


@router.post("/auth/login")
def login(body: LoginIn, request: Request, response: Response, db: Session = Depends(get_db)):
    try:
        user = auth.authenticate(db, body.email, body.password, body.totp, client_ip(request))
    except auth.AuthError as e:
        raise HTTPException(401, str(e)) from None
    token = auth.create_session(db, user, client_ip(request), request.headers.get("user-agent", ""))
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


@router.get("/me")
def me(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return me_payload(db, user)


class PasswordIn(BaseModel):
    old: str
    new: str


@router.post("/me/password")
def change_password(body: PasswordIn, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """تغيير كلمة المرور ينهي الجلسات على الأجهزة الأخرى، ويُبقي هذه الجلسة."""
    try:
        n = auth.change_password(db, user, body.old, body.new, keep_token=request.cookies.get(SESSION_COOKIE))
    except auth.AuthError as e:
        raise HTTPException(400, str(e)) from None
    db.commit()
    return {"ok": True, "other_sessions_ended": n}


@router.post("/me/totp/start")
def totp_start(user: User = Depends(current_user), db: Session = Depends(get_db)):
    uri = auth.start_totp(user)
    db.commit()
    return {"otpauth_uri": uri}


class CodeIn(BaseModel):
    code: str


@router.post("/me/totp/confirm")
def totp_confirm(body: CodeIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    try:
        auth.confirm_totp(db, user, body.code)
    except auth.AuthError as e:
        raise HTTPException(400, str(e)) from None
    db.commit()
    return {"ok": True}


class AcceptIn(BaseModel):
    token: str
    password: str
    full_name: str = Field("", max_length=200)
    totp: str | None = Field(None, max_length=12)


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
