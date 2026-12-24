"""سر التحقق بخطوتين: محفوظ مشفّرًا بسر البرنامج، وكل رمز يُقبل مرة واحدة.

القاعدة وحدها (أو نسخة منها) لا تكفي لتوليد رموز صاحب الحساب. الرمز الذي قُبل لا يُقبل ثانية خلال نافذته
(نحو 90 ثانية)، فمن رأى الرمز على كتف صاحبه أو التقطه لا يدخل به بعده (OWASP ASVS 2.8).
"""

from __future__ import annotations

import time

import pyotp

from marsad import crypto


def is_sealed(value: str | None) -> bool:
    """رمز Fernet يبدأ دائمًا بـ gAAAA؛ السر النصي القديم 32 حرفًا من A-Z2-7."""
    return bool(value) and value.startswith("gAAAA") and len(value) > 64


def seal(secret: str) -> str:
    return crypto.encrypt(secret)


def unseal(value: str | None) -> str | None:
    if not value:
        return None
    if not is_sealed(value):
        return value  # تثبيت قديم: يُشفَّر عند أول دخول ناجح
    return crypto.decrypt(value)


def _clock() -> float:
    return time.time()


def matching_step(secret: str | None, code: str | None, at: float | None = None) -> int | None:
    """رقم الخطوة الزمنية (30 ثانية) التي يطابقها الرمز ضمن نافذة ±1، أو None."""
    if not secret or not code:
        return None
    code = code.strip()[:12]
    if not code.isdigit():
        return None
    t = pyotp.TOTP(secret)
    now = at if at is not None else _clock()
    step = int(now // t.interval)
    for s in (step, step - 1, step + 1):
        if t.at(s * t.interval) == code:
            return s
    return None


def verify_once(user, code: str | None, pending: bool = False) -> bool:
    """يقبل الرمز مرة واحدة: خطوته أحدث من آخر رمز قُبل لهذا الحساب. يحدّث آخر خطوة، ويشفّر السر القديم النصي."""
    raw = user.totp_pending_secret if pending else user.totp_secret
    secret = unseal(raw)
    step = matching_step(secret, code)
    if step is None:
        return False
    last = getattr(user, "totp_last_step", None)
    if last is not None and step <= last:
        return False
    user.totp_last_step = step
    if raw and not is_sealed(raw):
        if pending:
            user.totp_pending_secret = seal(secret)
        else:
            user.totp_secret = seal(secret)
    return True
