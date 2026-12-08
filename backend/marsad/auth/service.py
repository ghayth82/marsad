"""الدخول: كلمات مرور Argon2، قفل مؤقت بعد محاولات خاطئة، تحقق بخطوتين، جلسات، ودعوات."""

from __future__ import annotations

import hashlib
import secrets
from datetime import datetime, timedelta

import pyotp
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError
from sqlalchemy import select
from sqlalchemy.orm import Session

from marsad.audit import record
from marsad.config import get_settings
from marsad.db import utcnow
from marsad.models import Invite, SessionToken, User
from marsad.core.arabic import count_ar

_ph = PasswordHasher()
TOKEN_W = ("رمز", "رمزان", "رموز", "رمزًا", False)
MIN_PASSWORD = 10


class AuthError(Exception):
    """رسالة آمنة للعرض: لا تكشف هل البريد موجود أم لا."""


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def hash_password(password: str) -> str:
    if len(password) < MIN_PASSWORD:
        raise AuthError(f"كلمة المرور قصيرة: {MIN_PASSWORD} أحرف على الأقل")
    return _ph.hash(password)


def normalize_email(email: str) -> str:
    return email.strip().lower()


# ---------- الدخول ----------

def authenticate(db: Session, email: str, password: str, totp_code: str | None = None,
                 ip: str = "", now: datetime | None = None) -> User:
    """الرد واحد للبريد غير الموجود والموقوف وكلمة المرور الخاطئة، والقفل لكل (بريد، جهاز) لا للحساب كله،
    فلا يُعرف وجود الحساب من الرد ولا يستطيع أحد أن يقفل حساب المدير عليه من جهاز آخر (throttle)."""
    from marsad.auth import throttle

    s = get_settings()
    now = now or utcnow()
    em = normalize_email(email)
    try:
        throttle.check(em, ip, s.max_failed_logins, s.lockout_minutes)
    except throttle.Throttled as e:
        raise AuthError(str(e)) from None
    user = db.scalar(select(User).where(User.email == em))
    generic = AuthError("البريد أو كلمة المرور غير صحيحة")

    def fail(action: str, target: tuple[str, str]) -> AuthError:
        r = throttle.failed(em, ip, s.max_failed_logins, s.lockout_minutes)
        if r["locked"] and user is not None:
            action = "login.lockout"
        record(db, user if user is not None and target[0] == "user" else None, action, *target, ip=ip)
        if r["ip_blocked"]:
            record(db, None, "login.ip_throttled", "ip", ip[:64], ip=ip)
        db.commit()
        return generic

    if user is None or not user.password_hash or not user.is_active:
        _ph.hash("timing-equalizer")  # لا نكشف وجود الحساب ولا إيقافه بفرق الوقت
        raise fail("login.failed", ("email", em) if user is None else ("user", str(user.id)))
    try:
        _ph.verify(user.password_hash, password)
    except (VerifyMismatchError, InvalidHashError):
        user.failed_logins += 1
        raise fail("login.failed", ("user", str(user.id))) from None
    if user.totp_enabled:
        if not totp_code:
            raise AuthError("أدخل رمز التحقق بخطوتين")
        if not pyotp.TOTP(user.totp_secret).verify(totp_code.strip(), valid_window=1):
            user.failed_logins += 1
            fail("login.totp_failed", ("user", str(user.id)))
            raise AuthError("رمز التحقق بخطوتين غير صحيح")
    if _ph.check_needs_rehash(user.password_hash):
        user.password_hash = _ph.hash(password)
    throttle.succeeded(em, ip)
    user.failed_logins = 0
    user.locked_until = None
    user.last_login_at = now
    record(db, user, "login.success", "user", str(user.id), ip=ip)
    return user


def create_session(db: Session, user: User, ip: str = "", user_agent: str = "") -> str:
    token = secrets.token_urlsafe(32)
    db.add(SessionToken(token_hash=_hash_token(token), user_id=user.id,
                        expires_at=utcnow() + timedelta(hours=get_settings().session_hours),
                        ip=ip[:64], user_agent=user_agent[:300]))
    return token


def user_from_session(db: Session, token: str | None) -> User | None:
    if not token:
        return None
    st = db.scalar(select(SessionToken).where(SessionToken.token_hash == _hash_token(token)))
    if st is None or st.expires_at <= utcnow():
        return None
    user = db.get(User, st.user_id)
    return user if user and user.is_active else None


def end_session(db: Session, token: str | None) -> None:
    if token:
        st = db.scalar(select(SessionToken).where(SessionToken.token_hash == _hash_token(token)))
        if st:
            db.delete(st)


def end_all_sessions(db: Session, user: User) -> None:
    for st in db.scalars(select(SessionToken).where(SessionToken.user_id == user.id)):
        db.delete(st)


# ---------- التحقق بخطوتين ----------

def start_totp(user: User) -> str:
    user.totp_secret = pyotp.random_base32()
    user.totp_enabled = False
    return pyotp.TOTP(user.totp_secret).provisioning_uri(name=user.email, issuer_name="Marsad")


def confirm_totp(db: Session, user: User, code: str) -> None:
    if not user.totp_secret or not pyotp.TOTP(user.totp_secret).verify(code.strip(), valid_window=1):
        raise AuthError("الرمز غير صحيح؛ تأكد من وقت جهازك وحاول مجددًا")
    user.totp_enabled = True
    record(db, user, "totp.enabled", "user", str(user.id))


def disable_totp(db: Session, actor: User, user: User) -> None:
    user.totp_enabled = False
    user.totp_secret = None
    record(db, actor, "totp.disabled", "user", str(user.id))


# ---------- الدعوات وإعادة تعيين كلمة السر ----------

def _close_invites(db: Session, user: User) -> None:
    """رابط جديد يُبطل كل رابط سابق لم يُستعمل (كما تقول الواجهة)."""
    for inv in db.scalars(select(Invite).where(Invite.user_id == user.id, Invite.used_at.is_(None))):
        inv.expires_at = min(inv.expires_at, utcnow())


def create_invite(db: Session, actor: User, user: User, days: int = 7) -> str:
    """رابط تفعيل لحساب لم تُختر له كلمة مرور بعد. الحساب المفعّل لا يُعاد تفعيله برابط: يُعاد تعيين كلمة سرّه صراحةً."""
    if user.password_hash:
        raise AuthError("هذا الحساب مفعّل وله كلمة مرور. إن نسيها صاحبها فاستعمل «إعادة تعيين كلمة السر».")
    _close_invites(db, user)
    token = secrets.token_urlsafe(32)
    db.add(Invite(token_hash=_hash_token(token), user_id=user.id, created_by=actor.id,
                  expires_at=utcnow() + timedelta(days=days)))
    record(db, actor, "invite.create", "user", str(user.id))
    return token


def revoke_share_tokens(db: Session, user: User) -> int:
    """يلغي رموز «أرسل إلى المرصد» الشخصية لهذا المستخدم نهائيًا (لا تعود إن فُعّل الحساب أو تغيّرت كلمة سرّه)."""
    from marsad.models.org import ApiToken

    n = 0
    for t in db.scalars(select(ApiToken).where(ApiToken.created_by == user.id, ApiToken.revoked_at.is_(None))):
        if "share.send" in (t.scopes or []):
            t.revoked_at = utcnow()
            n += 1
    return n


def reset_password(db: Session, actor: User, user: User, days: int = 2) -> tuple[str, int]:
    """«إعادة تعيين كلمة السر» بيد المدير: تُمسح كلمة السر الحالية، وتُنهى كل جلسات الحساب، وتُلغى رموز الإرسال،
    ويُبلَّغ صاحب الحساب داخل البرنامج، ويُسجَّل ذلك باسم المدير صراحةً. يعيد (الرابط، عدد الرموز الملغاة).
    التحقق بخطوتين يبقى كما هو: من يفتح الرابط يحتاج رمز صاحب الحساب أيضًا."""
    from marsad.models.engines import Notification

    user.password_hash = None
    end_all_sessions(db, user)
    n = revoke_share_tokens(db, user)
    _close_invites(db, user)
    token = secrets.token_urlsafe(32)
    db.add(Invite(token_hash=_hash_token(token), user_id=user.id, created_by=actor.id,
                  expires_at=utcnow() + timedelta(days=days)))
    who = actor.full_name or actor.email
    db.add(Notification(user_id=user.id, kind="account.password_reset",
                        text=f"أعاد «{who}» تعيين كلمة سرّك، فأُنهيت جلساتك كلها"
                             + (f" وأُلغيت رموز الإرسال ({count_ar(n, TOKEN_W)})" if n else "")
                             + ". إن لم تطلب ذلك فأبلغ مسؤول البرنامج فورًا. /me"))
    record(db, actor, "user.password_reset", "user", str(user.id), None,
           {"sessions_ended": True, "share_tokens_revoked": n, "two_step_kept": bool(user.totp_enabled)})
    return token, n


def accept_invite(db: Session, token: str, password: str, totp_code: str | None = None) -> User:
    inv = db.scalar(select(Invite).where(Invite.token_hash == _hash_token(token)))
    if inv is None or inv.used_at is not None or inv.expires_at <= utcnow():
        raise AuthError("رابط الدعوة غير صالح أو منتهٍ؛ اطلب رابطًا جديدًا من المدير")
    user = db.get(User, inv.user_id)
    if user is None or user.password_hash:
        # حساب له كلمة مرور لا تُغيَّر من رابط قديم؛ إعادة التعيين تمسحها أولًا
        raise AuthError("رابط الدعوة غير صالح أو منتهٍ؛ اطلب رابطًا جديدًا من المدير")
    if user.totp_enabled:
        if not totp_code:
            raise AuthError("أدخل رمز التحقق بخطوتين من تطبيقك لتكمل")
        if not pyotp.TOTP(user.totp_secret).verify(totp_code.strip(), valid_window=1):
            raise AuthError("رمز التحقق بخطوتين غير صحيح")
    user.password_hash = hash_password(password)
    inv.used_at = utcnow()
    end_all_sessions(db, user)  # لا تبقى جلسة قديمة بعد اختيار كلمة مرور جديدة
    record(db, user, "invite.accepted", "user", str(user.id))
    return user


def change_password(db: Session, user: User, old: str, new: str, keep_token: str | None = None) -> int:
    """يغيّر كلمة المرور وينهي كل الجلسات الأخرى (الأجهزة الأخرى)، ويُبقي الجلسة الحالية. يعيد عدد الجلسات المنتهية."""
    try:
        _ph.verify(user.password_hash or "", old)
    except (VerifyMismatchError, InvalidHashError):
        raise AuthError("كلمة المرور الحالية غير صحيحة") from None
    user.password_hash = hash_password(new)
    keep = _hash_token(keep_token) if keep_token else None
    n = 0
    for st in db.scalars(select(SessionToken).where(SessionToken.user_id == user.id)):
        if st.token_hash != keep:
            db.delete(st)
            n += 1
    record(db, user, "password.changed", "user", str(user.id), None, {"other_sessions_ended": n})
    return n
