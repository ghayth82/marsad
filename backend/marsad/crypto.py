"""تشفير الأسرار المحفوظة في قاعدة البيانات (مفاتيح المحركات).

المفتاح الرئيسي: MARSAD_SECRET_KEY (الخادم: .env، الجهاز: config/secrets.json يمرّره الغلاف).
إن لم يُضبط (التطوير)، يُولَّد مرة واحدة في config/secret.key.
"""

from __future__ import annotations

import base64
import hashlib
import secrets

from cryptography.fernet import Fernet, InvalidToken

from marsad.config import get_settings


_FILE_CACHE: dict[str, tuple[int, str]] = {}


def master_secret() -> str:
    """السر الرئيسي نفسه (نصًا): من الإعداد، أو من config/secret.key."""
    key = get_settings().secret_key
    if not key:
        from marsad.core.paths import config_dir

        d = config_dir()
        f = d / "secret.key"
        try:  # قراءة الملف مرة لكل تعديل له، لا لكل سجل يُفك تشفيره
            st = f.stat()
            hit = _FILE_CACHE.get(str(f))
            if hit and hit[0] == st.st_mtime_ns:
                return hit[1]
        except OSError:
            pass
        d.mkdir(parents=True, exist_ok=True)
        if not f.exists():
            f.write_text(secrets.token_hex(32))
            try:
                f.chmod(0o600)
            except OSError:
                pass
        key = f.read_text().strip()
        _FILE_CACHE[str(f)] = (f.stat().st_mtime_ns, key)
    return key


def derive(secret: str) -> bytes:
    return base64.urlsafe_b64encode(hashlib.sha256(("marsad:" + secret).encode()).digest())


_FERNET: dict[str, Fernet] = {}


def _fernet() -> Fernet:
    """كائن Fernet واحد لكل سر (فك تشفير آلاف السجلات دون اشتقاق المفتاح لكل سجل)."""
    sec = master_secret()
    f = _FERNET.get(sec)
    if f is None:
        _FERNET.clear()
        f = _FERNET[sec] = Fernet(derive(sec))
    return f


def _master() -> bytes:
    return derive(master_secret())


def encrypt(plain: str) -> str:
    return _fernet().encrypt(plain.encode()).decode()


def decrypt(token: str) -> str:
    try:
        return _fernet().decrypt(token.encode()).decode()
    except InvalidToken:
        raise ValueError("تعذّر فك تشفير المفتاح: تغيّر مفتاح التشفير الرئيسي؟ أدخل مفتاح المحرك من جديد.") from None


def mask(plain: str) -> str:
    return "…" + plain[-4:] if len(plain) > 8 else "مُدخل"
