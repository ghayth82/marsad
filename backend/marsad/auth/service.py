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
from marsad.auth import totp_store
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
        if r.get("acct_slowed") and user is not None:
            record(db, None, "login.account_slowed", "user", str(user.id), ip=ip)
        if user is not None and (r["locked"] or r.get("acct_slowed")) and throttle.should_notify(em):
            from marsad.models.engines import Notification

            db.add(Notification(user_id=user.id, kind="account.login_failures",
                                text="محاولات دخول خاطئة كثيرة على حسابك"
                                     + (f" (آخرها من {ip})" if ip else "")
                                     + ". إن لم تكن أنت فغيّر كلمة مرورك وفعّل التحقق بخطوتين. /me#sessions"))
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
        if not totp_store.verify_once(user, totp_code):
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


def device_label(user_agent: str) -> str:
    """وصف قصير للجهاز من ترويسة المتصفح: «Chrome على Windows»."""
    ua = user_agent or ""
    browser = next((n for k, n in (("Edg/", "Edge"), ("OPR/", "Opera"), ("Firefox/", "Firefox"), ("Chrome/", "Chrome"),
                                   ("Safari/", "Safari"), ("python", "برنامج"), ("curl", "برنامج")) if k.lower() in ua.lower()), "متصفح")
    osn = next((n for k, n in (("Windows", "Windows"), ("Android", "Android"), ("iPhone", "iPhone"), ("iPad", "iPad"),
                               ("Mac OS", "Mac"), ("Linux", "Linux")) if k in ua), "")
    return f"{browser} على {osn}" if osn else browser


def _device_key(user_agent: str) -> str:
    return hashlib.sha256(device_label(user_agent).encode()).hexdigest()[:16]


def create_session(db: Session, user: User, ip: str = "", user_agent: str = "", notify_new_device: bool = False) -> str:
    token = secrets.token_urlsafe(32)
    db.add(SessionToken(token_hash=_hash_token(token), user_id=user.id,
                        expires_at=utcnow() + timedelta(hours=get_settings().session_hours),
                        ip=ip[:64], user_agent=user_agent[:300], last_seen_at=utcnow()))
    key = _device_key(user_agent)
    known = list(user.known_devices or [])
    if key not in known:
        if notify_new_device and known:  # أول دخول على الإطلاق ليس «جهازًا جديدًا»
            from marsad.models.engines import Notification

            db.add(Notification(user_id=user.id, kind="account.new_device",
                                text=f"دخول إلى حسابك من جهاز جديد ({device_label(user_agent)}"
                                     + (f"، من {ip[:64]}" if ip else "") + "). إن لم يكن أنت فأنهِ الجلسة من «الجلسات والأجهزة» "
                                     "وغيّر كلمة مرورك. /me#sessions"))
            record(db, user, "login.new_device", "user", str(user.id), None, {"device": device_label(user_agent)}, ip=ip)
        user.known_devices = (known + [key])[-20:]
    return token


def sessions_of(db: Session, user: User, current_token: str | None) -> list[dict]:
    cur = _hash_token(current_token) if current_token else None
    rows = db.scalars(select(SessionToken).where(SessionToken.user_id == user.id, SessionToken.expires_at > utcnow())
                      .order_by(SessionToken.created_at.desc()))
    return [{"id": st.id, "device": device_label(st.user_agent), "ip": st.ip, "created_at": st.created_at.isoformat(),
             "last_seen_at": (st.last_seen_at or st.created_at).isoformat(), "expires_at": st.expires_at.isoformat(),
             "current": st.token_hash == cur} for st in rows]


def end_session_by_id(db: Session, user: User, sid: int) -> bool:
    st = db.get(SessionToken, sid)
    if st is None or st.user_id != user.id:
        return False
    db.delete(st)
    record(db, user, "session.ended", "user", str(user.id), None, {"device": device_label(st.user_agent), "ip": st.ip})
    return True


def end_other_sessions(db: Session, user: User, keep_token: str | None) -> int:
    keep = _hash_token(keep_token) if keep_token else None
    n = 0
    for st in db.scalars(select(SessionToken).where(SessionToken.user_id == user.id)):
        if st.token_hash != keep:
            db.delete(st)
            n += 1
    record(db, user, "session.ended_others", "user", str(user.id), None, {"count": n})
    return n


def touch_session(db: Session, token: str | None) -> None:
    """آخر نشاط للجلسة (مرة كل دقيقة على الأكثر). يُستدعى من نشاط المستخدم نفسه (الواجهة ترسله حين يكتب أو يضغط)،
    لا من الطلبات الدورية في الخلفية، فالصفحة المفتوحة وحدها لا تُبقي الجلسة حيّة."""
    if not token:
        return
    st = db.scalar(select(SessionToken).where(SessionToken.token_hash == _hash_token(token)))
    if st is not None and (st.last_seen_at is None or utcnow() - st.last_seen_at > timedelta(minutes=1)):
        st.last_seen_at = utcnow()


# ---------- إنهاء الجلسة بعد عدم النشاط ----------

IDLE_KEY = "security.idle"
IDLE_DEFAULT = {"minutes": 60, "privileged_minutes": 30, "privileged_roles": ["admin", "editor"]}
IDLE_MESSAGE = "انتهت الجلسة لعدم النشاط. ادخل من جديد لتكمل."
_IDLE_CACHE: dict = {"at": 0.0, "value": None}


def idle_policy(db: Session) -> dict:
    """مدة عدم النشاط قبل إنهاء الجلسة (بالدقائق، 0 = لا تنتهي إلا بعد مدتها المطلقة)، وأقصر لأدوار حساسة."""
    import time

    if _IDLE_CACHE["value"] is not None and time.monotonic() - _IDLE_CACHE["at"] < 30:
        return _IDLE_CACHE["value"]
    from marsad.rbac.service import get_setting

    v = {**IDLE_DEFAULT, **(get_setting(db, IDLE_KEY, {}) or {})}
    _IDLE_CACHE.update(at=time.monotonic(), value=v)
    return v


def forget_idle_policy() -> None:
    _IDLE_CACHE["value"] = None


def idle_minutes(db: Session, user: User) -> int:
    pol = idle_policy(db)
    base = int(pol.get("minutes") or 0)
    roles = set(pol.get("privileged_roles") or [])
    priv = int(pol.get("privileged_minutes") or 0)
    if priv and roles and any(ur.role and ur.role.key in roles for ur in user.roles):
        return min(base, priv) if base else priv
    return base


class IdleExpired(Exception):
    pass


def session_state(db: Session, token: str | None) -> tuple[User | None, str]:
    """(المستخدم، السبب): السبب «idle» إن انتهت الجلسة لعدم النشاط (تُحذف)، و«» غير ذلك."""
    if not token:
        return None, ""
    st = db.scalar(select(SessionToken).where(SessionToken.token_hash == _hash_token(token)))
    if st is None or st.expires_at <= utcnow():
        return None, ""
    user = db.get(User, st.user_id)
    if not (user and user.is_active):
        return None, ""
    mins = idle_minutes(db, user)
    seen = st.last_seen_at or st.created_at
    if mins and seen and utcnow() - seen > timedelta(minutes=mins):
        db.delete(st)
        try:
            db.commit()
        except Exception:  # noqa: BLE001 — حذف الجلسة المنتهية ليس شرطًا لرفضها
            db.rollback()
        return None, "idle"
    return user, ""


def user_from_session(db: Session, token: str | None) -> User | None:
    return session_state(db, token)[0]


def end_session(db: Session, token: str | None) -> None:
    if token:
        st = db.scalar(select(SessionToken).where(SessionToken.token_hash == _hash_token(token)))
        if st:
            db.delete(st)


def end_all_sessions(db: Session, user: User) -> None:
    for st in db.scalars(select(SessionToken).where(SessionToken.user_id == user.id)):
        db.delete(st)


# ---------- التحقق بخطوتين ----------

def _check_password(user: User, password: str | None) -> None:
    try:
        _ph.verify(user.password_hash or "", password or "")
    except (VerifyMismatchError, InvalidHashError):
        raise AuthError("كلمة المرور غير صحيحة") from None


def _check_code(user: User, code: str | None) -> None:
    if not code or not user.totp_secret or not totp_store.verify_once(user, code):
        raise AuthError("رمز التحقق بخطوتين الحالي غير صحيح")


def start_totp(user: User, password: str | None = None, code: str | None = None) -> str:
    """ربط تطبيق المصادقة. إن كان التحقق بخطوتين مفعّلًا فإعادة الربط تحتاج كلمة المرور ورمزًا من التطبيق الحالي،
    والسر الحالي يبقى يعمل حتى يُؤكَّد الجديد (فلا يوقفه من وصل إلى جلسة مفتوحة وحدها)."""
    if user.totp_enabled:
        _check_password(user, password)
        _check_code(user, code)
    secret = pyotp.random_base32()
    user.totp_pending_secret = totp_store.seal(secret)  # السر مشفّرًا في القاعدة
    return pyotp.TOTP(secret).provisioning_uri(name=user.email, issuer_name="Marsad")


def confirm_totp(db: Session, user: User, code: str) -> None:
    secret = user.totp_pending_secret
    if not secret and not user.totp_enabled:  # ربط بدأ قبل الترقية (السر في totp_secret)
        secret = user.totp_secret
    plain = totp_store.unseal(secret)
    step = totp_store.matching_step(plain, code)
    if step is None:
        raise AuthError("الرمز غير صحيح؛ تأكد من وقت جهازك وحاول مجددًا")
    again = user.totp_enabled
    user.totp_secret = totp_store.seal(plain)
    user.totp_last_step = step  # رمز التأكيد نفسه لا يصلح للدخول بعده
    user.totp_pending_secret = None
    user.totp_enabled = True
    record(db, user, "totp.rebound" if again else "totp.enabled", "user", str(user.id))
    if again:
        from marsad.models.engines import Notification

        db.add(Notification(user_id=user.id, kind="account.totp_changed",
                            text="رُبط التحقق بخطوتين لحسابك بتطبيق جديد؛ التطبيق السابق لم يعد يعمل. إن لم تفعل ذلك فأبلغ المسؤول فورًا. /me#security"))


def disable_own_totp(db: Session, user: User, password: str, code: str) -> None:
    """إيقاف التحقق بخطوتين بيد صاحبه: كلمة المرور ورمز من التطبيق، ويُبلَّغ ويُسجَّل."""
    if not user.totp_enabled:
        raise AuthError("التحقق بخطوتين غير مفعّل")
    if is_required(db, user):
        raise AuthError("التحقق بخطوتين إلزامي لدورك؛ لا يمكن إيقافه. أعد ربطه بتطبيق آخر إن غيّرت هاتفك.")
    _check_password(user, password)
    _check_code(user, code)
    user.totp_enabled = False
    user.totp_secret = None
    user.totp_pending_secret = None
    record(db, user, "totp.disabled", "user", str(user.id))
    from marsad.models.engines import Notification

    db.add(Notification(user_id=user.id, kind="account.totp_changed",
                        text="أُوقف التحقق بخطوتين لحسابك. إن لم تفعل ذلك فغيّر كلمة مرورك وأبلغ المسؤول فورًا. /me#security"))


REQUIRE_2FA_KEY = "security.require_2fa_roles"


def is_required(db: Session, user: User) -> bool:
    """سياسة اختيارية: التحقق بخطوتين إلزامي لأدوار يحددها المدير (المدير والمحرّر مثلًا)."""
    from marsad.rbac.service import get_setting

    roles = set(get_setting(db, REQUIRE_2FA_KEY, []) or [])
    if not roles:
        return False
    return any(ur.role and ur.role.key in roles for ur in user.roles)


def disable_totp(db: Session, actor: User, user: User) -> None:
    """إعادة تعيين التحقق بخطوتين بيد المدير (هاتف ضاع): يُبلَّغ صاحب الحساب."""
    user.totp_enabled = False
    user.totp_secret = None
    user.totp_pending_secret = None
    record(db, actor, "totp.disabled", "user", str(user.id))
    if actor is not None and actor.id != user.id:
        from marsad.models.engines import Notification

        who = actor.full_name or actor.email
        db.add(Notification(user_id=user.id, kind="account.totp_changed",
                            text=f"أوقف «{who}» التحقق بخطوتين لحسابك. فعّله من جديد من «تفضيلاتي». إن لم تطلب ذلك فأبلغ المسؤول. /me#security"))


# ---------- الدعوات وإعادة تعيين كلمة المرور ----------

def _close_invites(db: Session, user: User) -> None:
    """رابط جديد يُبطل كل رابط سابق لم يُستعمل (كما تقول الواجهة)."""
    for inv in db.scalars(select(Invite).where(Invite.user_id == user.id, Invite.used_at.is_(None))):
        inv.expires_at = min(inv.expires_at, utcnow())


def create_invite(db: Session, actor: User, user: User, days: int = 7) -> str:
    """رابط تفعيل لحساب لم تُختر له كلمة مرور بعد. الحساب المفعّل لا يُعاد تفعيله برابط: يُعاد تعيين كلمة مروره صراحةً."""
    if user.password_hash:
        raise AuthError("هذا الحساب مفعّل وله كلمة مرور. إن نسيها صاحبها فاستعمل «إعادة تعيين كلمة المرور».")
    _close_invites(db, user)
    token = secrets.token_urlsafe(32)
    db.add(Invite(token_hash=_hash_token(token), user_id=user.id, created_by=actor.id,
                  expires_at=utcnow() + timedelta(days=days)))
    record(db, actor, "invite.create", "user", str(user.id))
    return token


def revoke_share_tokens(db: Session, user: User) -> int:
    """يلغي رموز «أرسل إلى المرصد» الشخصية لهذا المستخدم نهائيًا (لا تعود إن فُعّل الحساب أو تغيّرت كلمة مروره)."""
    from marsad.models.org import ApiToken

    n = 0
    for t in db.scalars(select(ApiToken).where(ApiToken.created_by == user.id, ApiToken.revoked_at.is_(None))):
        if "share.send" in (t.scopes or []):
            t.revoked_at = utcnow()
            n += 1
    return n


def reset_password(db: Session, actor: User, user: User, days: int = 2) -> tuple[str, int]:
    """«إعادة تعيين كلمة المرور» بيد المدير: تُمسح كلمة المرور الحالية، وتُنهى كل جلسات الحساب، وتُلغى رموز الإرسال،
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
                        text=f"أعاد «{who}» تعيين كلمة مرورك، فأُنهيت جلساتك كلها"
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
        if not totp_store.verify_once(user, totp_code):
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
    from marsad.desk import vault

    vault.change_password(user, old, new)  # مفتاح دفتر المصادر يُغلَّف بكلمة المرور الجديدة
    keep = _hash_token(keep_token) if keep_token else None
    n = 0
    for st in db.scalars(select(SessionToken).where(SessionToken.user_id == user.id)):
        if st.token_hash != keep:
            db.delete(st)
            n += 1
    record(db, user, "password.changed", "user", str(user.id), None, {"other_sessions_ended": n})
    return n
