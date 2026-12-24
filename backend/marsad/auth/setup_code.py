"""رمز الإعداد لأول تشغيل: لا يُنشئ حساب المدير أول من يصل إلى الخادم.

- الخادم: رمز لمرة واحدة يطبعه أمر التثبيت (install.sh يضعه في .env باسم MARSAD_SETUP_CODE) ويُكتب في سجل الحاوية
  عند البدء ما دام البرنامج لم يُعدّ. إن لم يُضبط في البيئة يولّده البرنامج ويحفظه في config/setup-code.txt.
  «/api/setup» يرفض الطلب دون الرمز الصحيح.
- الجهاز (والنسخة المحمولة): لا رمز، لكن الإعداد يُقبل من الجهاز نفسه فقط (127.0.0.1)، وترويسة Host من القائمة
  المسموحة (main.HostAllowlist)، فلا تُعدّه صفحة من موقع آخر ولا جهاز على الشبكة.
"""

from __future__ import annotations

import hmac
import logging
import os
import secrets

from marsad.config import get_settings

log = logging.getLogger(__name__)
FILE = "setup-code.txt"
LOOPBACK = {"127.0.0.1", "::1", "localhost", "testclient"}


def _server() -> bool:
    return get_settings().mode == "server"


def required() -> bool:
    return _server()


def _file():
    from marsad.core.paths import config_dir

    return config_dir() / FILE


def current(create: bool = True) -> str | None:
    env = os.environ.get("MARSAD_SETUP_CODE", "").strip()
    if env:
        return env
    f = _file()
    if f.exists():
        return f.read_text(encoding="utf-8").strip() or None
    if not create:
        return None
    code = "-".join(secrets.token_hex(2).upper() for _ in range(4))
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(code, encoding="utf-8")
    try:
        f.chmod(0o600)
    except OSError:
        pass
    return code


def announce(needs_setup: bool) -> None:
    """عند بدء الخادم وقبل الإعداد: الرمز في السجل (docker compose logs api)."""
    if needs_setup and _server():
        code = current()
        msg = f"رمز الإعداد لأول حساب مدير: {code}  (يُطلب في صفحة الإعداد، ويبطل بعد إنشاء الحساب)"
        log.warning(msg)
        print(msg, flush=True)


def _norm(code: str) -> str:
    return "".join(ch for ch in (code or "").upper() if ch.isalnum())


def check(code: str, ip: str) -> str | None:
    """None إن قُبل الطلب، وإلا رسالة الرفض."""
    from marsad.auth import throttle

    if _server():
        try:
            throttle.guard("setup", ip or "?", 10, 15 * 60)
        except throttle.Throttled as e:
            return str(e)
        want = current()
        if not want or not hmac.compare_digest(_norm(want), _norm(code)):
            throttle.miss("setup", ip or "?")
            return ("رمز الإعداد غير صحيح. تجده في آخر ما طبعه أمر التثبيت، أو في سجل البرنامج على الخادم: "
                    "marsad logs (سطر «رمز الإعداد»).")
        return None
    if (ip or "") not in LOOPBACK:
        return "إعداد البرنامج لأول مرة يتم من الجهاز نفسه فقط."
    return None


def consume() -> None:
    """بعد إنشاء المدير: الملف المولَّد يُحذف (رمز البيئة لا يعود صالحًا لأن الإعداد يرفض متى وُجد حساب)."""
    try:
        _file().unlink(missing_ok=True)
    except OSError:
        pass
