"""إبطاء محاولات الدخول الخاطئة دون أن يُقفل أحدٌ حسابَ غيره.

- لكل (بريد، جهاز): بعد عدد من المحاولات الخاطئة يُقفل الدخول بهذا البريد من هذا الجهاز وحده مدة محددة،
  فلا يستطيع من يعرف بريد المدير أن يقفل حسابه عليه من جهاز آخر. والبريد غير الموجود يُعامل بالطريقة نفسها
  تمامًا (الرسالة والقفل)، فلا يُعرف من الرد هل الحساب موجود.
- لكل جهاز: بعد محاولات خاطئة كثيرة بأي بريد خلال ربع ساعة، يُطلب الانتظار، وتتضاعف مدة الانتظار مع كل محاولة
  خاطئة بعدها (حتى ربع ساعة)، فلا تُجرَّب كلمات المرور على حسابات كثيرة.

الحالة في ذاكرة الخادم (عملية واحدة على الجهاز والخادم، مثل «الحضور»)، فلا تُكتب في القاعدة مع كل محاولة.
"""

from __future__ import annotations

import threading
import time

from marsad.core.arabic import count_ar

IP_WINDOW = 15 * 60
IP_LIMIT = 20          # محاولات خاطئة من جهاز واحد خلال ربع ساعة قبل الإبطاء
IP_BASE_WAIT = 30      # ثانية، وتتضاعف مع كل محاولة خاطئة بعد الحد
IP_MAX_WAIT = 15 * 60

_LOCK = threading.Lock()
_IP: dict[str, dict] = {}        # ip → {"fails": [t...], "until": t, "extra": n}
_KEY: dict[tuple[str, str], dict] = {}  # (email, ip) → {"fails": n, "until": t}


class Throttled(Exception):
    """رسالة عربية آمنة للعرض، ومعها مدة الانتظار بالثواني."""

    def __init__(self, message: str, wait: int):
        super().__init__(message)
        self.wait = wait


def _wait_text(secs: float) -> str:
    secs = max(1, int(secs + 0.999))
    if secs < 60:
        return count_ar(secs, ("ثانية", "ثانيتان", "ثوانٍ", "ثانية", True))
    return count_ar((secs + 59) // 60, "minute")


def reset() -> None:
    with _LOCK:
        _IP.clear()
        _KEY.clear()
        _MISSES.clear()


def check(email: str, ip: str, max_fails: int, lock_minutes: int, now: float | None = None) -> None:
    """قبل التحقق من كلمة المرور: يرفع Throttled إن كان هذا الجهاز أو هذا (البريد، الجهاز) ممنوعًا الآن."""
    now = now or time.time()
    with _LOCK:
        b = _IP.get(ip)
        if b and b.get("until", 0) > now:
            w = b["until"] - now
            raise Throttled(f"محاولات دخول خاطئة كثيرة من هذا الجهاز. انتظر {_wait_text(w)} ثم حاول مجددًا.", int(w) + 1)
        k = _KEY.get((email, ip))
        if k and k.get("until", 0) > now:
            w = k["until"] - now
            raise Throttled(f"الدخول بهذا البريد مقفل مؤقتًا من هذا الجهاز بعد محاولات خاطئة. حاول بعد {_wait_text(w)}.",
                            int(w) + 1)


def failed(email: str, ip: str, max_fails: int, lock_minutes: int, now: float | None = None) -> dict:
    """محاولة خاطئة: تُحسب على الجهاز وعلى (البريد، الجهاز). يعيد ما تغيّر: {"locked": bool, "ip_blocked": bool}."""
    now = now or time.time()
    out = {"locked": False, "ip_blocked": False}
    with _LOCK:
        b = _IP.setdefault(ip, {"fails": [], "until": 0, "extra": 0})
        b["fails"] = [t for t in b["fails"] if now - t < IP_WINDOW] + [now]
        if len(b["fails"]) > IP_LIMIT:
            b["extra"] = b["extra"] + 1 if b.get("until", 0) > now - IP_WINDOW else 1
            b["until"] = now + min(IP_MAX_WAIT, IP_BASE_WAIT * 2 ** (b["extra"] - 1))
            out["ip_blocked"] = b["extra"] == 1
        k = _KEY.setdefault((email, ip), {"fails": 0, "until": 0})
        if k.get("until", 0) and k["until"] <= now:
            k["until"] = 0
        k["fails"] += 1
        if k["fails"] >= max_fails:
            k["fails"] = 0
            k["until"] = now + lock_minutes * 60
            out["locked"] = True
    return out


def succeeded(email: str, ip: str) -> None:
    with _LOCK:
        _KEY.pop((email, ip), None)


def unlock(email: str) -> None:
    """فتح المدير لحساب: يزول قفل هذا البريد من كل الأجهزة."""
    with _LOCK:
        for key in [k for k in _KEY if k[0] == email]:
            _KEY.pop(key, None)


def locked(email: str, now: float | None = None) -> bool:
    now = now or time.time()
    with _LOCK:
        return any(k[0] == email and v.get("until", 0) > now for k, v in _KEY.items())


# ---------- حد عام للمحاولات الخاطئة (رمز انضمام الصف وغيره) ----------

_MISSES: dict[tuple[str, str], list[float]] = {}


def guard(bucket: str, key: str, limit: int, window: int, now: float | None = None) -> None:
    """قبل المحاولة: يرفع Throttled إن تجاوز هذا المفتاح limit محاولة خاطئة خلال window ثانية."""
    now = now or time.time()
    with _LOCK:
        lst = [t for t in _MISSES.get((bucket, key), []) if now - t < window]
        _MISSES[(bucket, key)] = lst
        if len(lst) >= limit:
            w = window - (now - lst[0])
            raise Throttled(f"محاولات خاطئة كثيرة. انتظر {_wait_text(w)} ثم حاول مجددًا.", int(w) + 1)


def miss(bucket: str, key: str, now: float | None = None) -> None:
    with _LOCK:
        _MISSES.setdefault((bucket, key), []).append(now or time.time())
