"""«القفل السريع» (وضع السفر): للصحفي عند الحدود أو تحت الضغط أو إن خاف مصادرة جهازه.

ضغطة واحدة:
1. يقفل دفتر مصادره (مفتاحه لا يبقى في أي جلسة، ولا يفتحه الدخول بكلمة المرور حتى يُرفع القفل).
2. يخرجه من كل الأجهزة.
3. (اختياري، مفعّل افتراضيًا) يخفي تحقيقاته والشائعات المعلّمة سرية عنه حتى بعد الدخول من جديد.

يُرفع القفل برمز الرجوع (يجهّزه مسبقًا ويحفظه بعيدًا عن الجهاز، أو يظهر مرة واحدة عند القفل) أو برمز استرداد الدفتر.
لا يُحذف شيء، ولا يرى غيره شيئًا تغيّر.
"""

from __future__ import annotations

import hashlib
import secrets
from datetime import timedelta

from sqlalchemy.orm import Session

from marsad.audit import record
from marsad.db import utcnow
from marsad.models import User

MAX_TRIES = 5
COOLDOWN = timedelta(minutes=15)


class TravelError(Exception):
    pass


def _key(uid: int) -> str:
    return f"travel.lock.{uid}"


def _prep_key(uid: int) -> str:
    return f"travel.prepared.{uid}"


def _h(code: str) -> str:
    from marsad.desk.vault import _norm_code

    return hashlib.sha256(("marsad-travel:" + _norm_code(code)).encode()).hexdigest()


def _get(db: Session, key: str) -> dict:
    from marsad.rbac.service import get_setting

    return get_setting(db, key, {}) or {}


def _set(db: Session, key: str, value: dict | None, actor=None) -> None:
    from marsad.audit import quiet_setting

    quiet_setting(db, key, value or {})  # لا بصمات في سجل العمليات؛ القفل والرفع يُسجَّلان بأسماء واضحة


def state(db: Session, user: User) -> dict:
    s = _get(db, _key(user.id))
    return {"locked": bool(s.get("locked_at")), "hide": bool(s.get("hide")), "locked_at": s.get("locked_at"),
            "prepared": bool(_get(db, _prep_key(user.id)).get("hash")), "has_vault_code": bool(user.contacts_priv_rc)}


def hiding(db: Session, user: User | None) -> bool:
    """هل يُخفى عن هذا المستخدم الآن ما هو حساس (تحقيقاته والشائعات السرية)؟"""
    if user is None or getattr(user, "id", None) is None:
        return False
    s = _get(db, _key(user.id))
    return bool(s.get("locked_at") and s.get("hide"))


def vault_locked(db: Session, user: User | None) -> bool:
    if user is None or getattr(user, "id", None) is None:
        return False
    return bool(_get(db, _key(user.id)).get("locked_at"))


def prepare(db: Session, user: User) -> str:
    """«جهّز رمز الرجوع» قبل السفر: يظهر مرة واحدة؛ احفظه في مكان آخر غير الجهاز."""
    from marsad.desk.vault import recovery_code

    code = recovery_code()
    _set(db, _prep_key(user.id), {"hash": _h(code), "at": utcnow().isoformat(timespec="seconds")}, user)
    record(db, user, "travel.prepare", "user", str(user.id))
    return code


def lock(db: Session, user: User, hide: bool = True, ip: str = "") -> dict:
    from marsad.auth.service import end_all_sessions

    prep = _get(db, _prep_key(user.id)).get("hash")
    code = None
    if not prep:
        from marsad.desk.vault import recovery_code

        code = recovery_code()
        prep = _h(code)
    _set(db, _key(user.id), {"locked_at": utcnow().isoformat(timespec="seconds"), "hide": bool(hide), "hash": prep, "tries": 0}, user)
    end_all_sessions(db, user)
    record(db, user, "travel.lock", "user", str(user.id), None, {"hide": bool(hide)}, ip=ip)
    return {"locked": True, "hide": bool(hide), "code": code,
            "message": "قُفل دفترك وخرجت من كل الأجهزة." + (" تحقيقاتك والشائعات السرية مخفية حتى ترفع القفل." if hide else "")
                       + (" رمز الرجوع يظهر الآن مرة واحدة: احفظه بعيدًا عن هذا الجهاز." if code else
                          " ارفع القفل برمز الرجوع الذي جهّزته، أو برمز استرداد الدفتر.")}


def release(db: Session, user: User, code: str) -> dict:
    s = _get(db, _key(user.id))
    if not s.get("locked_at"):
        return state(db, user)
    now = utcnow()
    until = s.get("cooldown_until")
    if until and until > now.isoformat():
        raise TravelError("محاولات كثيرة خاطئة. انتظر ربع ساعة ثم حاول.")
    ok = secrets.compare_digest(_h(code), s.get("hash") or "")
    if not ok and user.contacts_priv_rc:
        from marsad.desk.vault import _norm_code, _unwrap_priv

        ok = _unwrap_priv(user.contacts_priv_rc, _norm_code(code)) is not None
    if not ok:
        tries = int(s.get("tries") or 0) + 1
        s["tries"] = tries
        if tries >= MAX_TRIES:
            s["tries"], s["cooldown_until"] = 0, (now + COOLDOWN).isoformat()
        _set(db, _key(user.id), s, user)
        record(db, user, "travel.release_failed", "user", str(user.id))
        raise TravelError("الرمز غير صحيح")
    _set(db, _key(user.id), {}, user)
    _set(db, _prep_key(user.id), {}, user)  # رمز الرجوع للاستعمال مرة واحدة
    record(db, user, "travel.release", "user", str(user.id))
    return {**state(db, user), "message": "رُفع القفل. افتح دفتر مصادرك بكلمة مرورك من «دفتر المصادر»."}
