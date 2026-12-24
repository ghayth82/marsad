"""إبطاء محاولات الدخول الخاطئة دون أن يُقفل أحدٌ حسابَ غيره.

- لكل (بريد، جهاز): بعد عدد من المحاولات الخاطئة يُقفل الدخول بهذا البريد من هذا الجهاز وحده مدة محددة،
  فلا يستطيع من يعرف بريد المدير أن يقفل حسابه عليه من جهاز آخر. والبريد غير الموجود يُعامل بالطريقة نفسها
  تمامًا (الرسالة والقفل)، فلا يُعرف من الرد هل الحساب موجود.
- لكل جهاز: بعد محاولات خاطئة كثيرة بأي بريد خلال ربع ساعة، يُطلب الانتظار، وتتضاعف مدة الانتظار مع كل محاولة
  خاطئة بعدها (حتى ربع ساعة)، فلا تُجرَّب كلمات المرور على حسابات كثيرة.

- لكل حساب من كل الأجهزة معًا: بعد محاولات خاطئة كثيرة على البريد نفسه من أجهزة مختلفة خلال ربع ساعة، تتباطأ
  المحاولات (انتظار يتضاعف حتى 5 دقائق) لا قفل كامل، فلا يُقفل صاحب الحساب عن حسابه. والجهاز الذي دخل منه صاحب
  الحساب بنجاح من قبل لا يتباطأ، فيستطيع الدخول وإن كان أحد يجرّب كلمات المرور على حسابه.
- القوائم تُقلَّم: ما انتهت مدته يُحذف، ولا تتجاوز أي قائمة حدًا أعلى (بريد طويل جدًا أو ملايين المحاولات لا تملأ الذاكرة).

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

ACCT_WINDOW = 15 * 60
ACCT_LIMIT = 10        # محاولات خاطئة على حساب واحد من كل الأجهزة قبل الإبطاء
ACCT_BASE_WAIT = 15
ACCT_MAX_WAIT = 5 * 60
GOOD_DAYS = 30         # جهاز دخل منه صاحب الحساب بنجاح لا يتباطأ مدة شهر
MAX_ENTRIES = 20000    # حد أعلى لكل قائمة في الذاكرة
KEY_LEN = 255          # البريد يُقص لطول عموده في القاعدة

_LOCK = threading.Lock()
_IP: dict[str, dict] = {}        # ip → {"fails": [t...], "until": t, "extra": n}
_KEY: dict[tuple[str, str], dict] = {}  # (email, ip) → {"fails": n, "until": t, "at": t}
_ACCT: dict[str, list[float]] = {}      # email → [t...]
_GOOD: dict[tuple[str, str], float] = {}  # (email, ip) → آخر دخول ناجح
_NOTIFIED: dict[str, float] = {}         # email → آخر تنبيه لصاحب الحساب
_LAST_PRUNE = [0.0]


def _prune(now: float) -> None:
    """يُستدعى تحت القفل: يحذف المنتهي، ويقص الزائد عن الحد بدءًا بالأقدم."""
    if 0 <= now - _LAST_PRUNE[0] < 30 and max(len(_IP), len(_KEY), len(_ACCT), len(_MISSES)) < MAX_ENTRIES:
        return
    _LAST_PRUNE[0] = now
    for ip in [k for k, b in _IP.items() if b.get("until", 0) <= now and all(now - t >= IP_WINDOW for t in b["fails"])]:
        _IP.pop(ip, None)
    for k in [k for k, v in _KEY.items() if v.get("until", 0) <= now and now - v.get("at", 0) >= IP_WINDOW]:
        _KEY.pop(k, None)
    for k in [k for k, v in _ACCT.items() if not v or now - v[-1] >= ACCT_WINDOW + ACCT_MAX_WAIT]:
        _ACCT.pop(k, None)
    for k in [k for k, t in _GOOD.items() if now - t >= GOOD_DAYS * 86400]:
        _GOOD.pop(k, None)
    for k in [k for k, v in _MISSES.items() if not v or now - v[-1] >= 3600]:
        _MISSES.pop(k, None)
    for d, age in ((_IP, lambda v: max(v["fails"] or [0])), (_KEY, lambda v: v.get("at", 0)),
                   (_ACCT, lambda v: v[-1] if v else 0), (_GOOD, lambda v: v), (_MISSES, lambda v: v[-1] if v else 0)):
        if len(d) > MAX_ENTRIES:
            for k in sorted(d, key=lambda k: age(d[k]))[: len(d) - MAX_ENTRIES]:
                d.pop(k, None)


def _acct_wait(email: str, ip: str, now: float) -> float:
    """كم ينتظر هذا الجهاز قبل محاولة أخرى على هذا الحساب (0 = لا انتظار)."""
    if (email, ip) in _GOOD:
        return 0
    fails = [t for t in _ACCT.get(email, []) if now - t < ACCT_WINDOW]
    over = len(fails) - ACCT_LIMIT
    if over < 0:
        return 0
    wait = min(ACCT_MAX_WAIT, ACCT_BASE_WAIT * 2 ** min(over, 10))
    return max(0, fails[-1] + wait - now)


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
        _ACCT.clear()
        _GOOD.clear()
        _NOTIFIED.clear()
        _LAST_PRUNE[0] = 0.0


def check(email: str, ip: str, max_fails: int, lock_minutes: int, now: float | None = None) -> None:
    """قبل التحقق من كلمة المرور: يرفع Throttled إن كان هذا الجهاز أو هذا (البريد، الجهاز) ممنوعًا الآن."""
    now = now or time.time()
    email = email[:KEY_LEN]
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
        w = _acct_wait(email, ip, now)
        if w > 0:
            raise Throttled(f"محاولات دخول خاطئة كثيرة على هذا الحساب من أجهزة مختلفة. انتظر {_wait_text(w)} ثم حاول مجددًا.",
                            int(w) + 1)


def failed(email: str, ip: str, max_fails: int, lock_minutes: int, now: float | None = None) -> dict:
    """محاولة خاطئة: تُحسب على الجهاز وعلى (البريد، الجهاز) وعلى الحساب كله.
    يعيد ما تغيّر: {"locked": bool, "ip_blocked": bool, "acct_slowed": bool}."""
    now = now or time.time()
    email = email[:KEY_LEN]
    out = {"locked": False, "ip_blocked": False, "acct_slowed": False}
    with _LOCK:
        _prune(now)
        a = [t for t in _ACCT.get(email, []) if now - t < ACCT_WINDOW][-(ACCT_LIMIT + 20):] + [now]
        _ACCT[email] = a
        out["acct_slowed"] = len(a) == ACCT_LIMIT + 1
        b = _IP.setdefault(ip, {"fails": [], "until": 0, "extra": 0})
        b["fails"] = [t for t in b["fails"] if now - t < IP_WINDOW] + [now]
        if len(b["fails"]) > IP_LIMIT:
            b["extra"] = b["extra"] + 1 if b.get("until", 0) > now - IP_WINDOW else 1
            b["until"] = now + min(IP_MAX_WAIT, IP_BASE_WAIT * 2 ** (b["extra"] - 1))
            out["ip_blocked"] = b["extra"] == 1
        k = _KEY.setdefault((email, ip), {"fails": 0, "until": 0, "at": now})
        if k.get("until", 0) and k["until"] <= now:
            k["until"] = 0
        k["fails"] += 1
        k["at"] = now
        if k["fails"] >= max_fails:
            k["fails"] = 0
            k["until"] = now + lock_minutes * 60
            out["locked"] = True
    return out


def succeeded(email: str, ip: str, now: float | None = None) -> None:
    email = email[:KEY_LEN]
    with _LOCK:
        _KEY.pop((email, ip), None)
        _GOOD[(email, ip)] = now or time.time()


def should_notify(email: str, every: int = 3600, now: float | None = None) -> bool:
    """تنبيه صاحب الحساب بمحاولات خاطئة مرة في الساعة على الأكثر."""
    now = now or time.time()
    with _LOCK:
        if now - _NOTIFIED.get(email, 0) < every:
            return False
        _NOTIFIED[email] = now
        return True


def unlock(email: str) -> None:
    """فتح المدير لحساب: يزول قفل هذا البريد من كل الأجهزة."""
    with _LOCK:
        for key in [k for k in _KEY if k[0] == email]:
            _KEY.pop(key, None)
        _ACCT.pop(email, None)


def locked(email: str, now: float | None = None) -> bool:
    now = now or time.time()
    with _LOCK:
        return any(k[0] == email and v.get("until", 0) > now for k, v in _KEY.items())


# ---------- حد عام للمحاولات الخاطئة (رمز انضمام الصف وغيره) ----------

_MISSES: dict[tuple[str, str], list[float]] = {}


def guard(bucket: str, key: str, limit: int, window: int, now: float | None = None) -> None:
    """قبل المحاولة: يرفع Throttled إن تجاوز هذا المفتاح limit محاولة خاطئة خلال window ثانية."""
    now = now or time.time()
    key = key[:KEY_LEN]
    with _LOCK:
        lst = [t for t in _MISSES.get((bucket, key), []) if now - t < window]
        if not lst:
            _MISSES.pop((bucket, key), None)
            return
        _MISSES[(bucket, key)] = lst
        if len(lst) >= limit:
            w = window - (now - lst[0])
            raise Throttled(f"محاولات خاطئة كثيرة. انتظر {_wait_text(w)} ثم حاول مجددًا.", int(w) + 1)


def miss(bucket: str, key: str, now: float | None = None) -> None:
    now = now or time.time()
    key = key[:KEY_LEN]
    with _LOCK:
        _prune(now)
        lst = _MISSES.setdefault((bucket, key), [])
        lst.append(now)
        del lst[:-100]
