"""إعادة المحاولة الذكية مع مزوّدي المحركات.

مأخوذ من فكرة في opencode (MIT): packages/core/src/model-retry.ts — أعيدت كتابته بلغة بايثون بقواعد البرنامج.

- أعطال عابرة (429، 500/502/503/504/529، مهلة، اتصال انقطع): نعيد بمهلة تتضاعف من ثانيتين، لا تزيد الفجوة الواحدة
  على 10 ثوانٍ، مع تذبذب عشوائي صغير، حتى 10 محاولات. المهلة (timeout) تُعاد 3 مرات على الأكثر: كل محاولة منها
  انتظرت دقائق أصلًا.
- «Retry-After» من المزوّد يُحترم إن كان معقولًا (حتى 60 ثانية للفجوة الواحدة). قيمة أكبر = نتوقف برسالة واضحة.
- «لا طريق إلى الشبكة» (اسم لا يُحلّ، لا مسار): في طلب ينتظره الصحفي نتوقف فورًا برسالة الانقطاع؛ في مهمة خلفية
  ننتظر عودة الاتصال حتى ساعة تقريبًا (فجوة حتى 30 ثانية)، ثم نفشل برسالة واضحة.
- لا إعادة أبدًا لأخطاء 400/401/403/404 ولا لمشكلات المحتوى أو الشهادة أو الوكيل.
- لا إعادة إن كانت ستتجاوز حد الإنفاق (may_retry يقرّر)، ولا ازدواج في الكلفة: تُحسب كلفة المحاولة الناجحة وحدها
  (المحاولات الفاشلة لم تُرجع رموزًا تُحسب).
- النوم والساعة والعشوائية تُحقن، فلا تنام الاختبارات.
"""

from __future__ import annotations

import errno
import random
import socket
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from email.utils import parsedate_to_datetime

import httpx

from marsad.engines.providers import ProviderError

MAX_ATTEMPTS = 10           # المحاولة الأولى + 9 إعادات
BASE_S = 2.0
GAP_CAP_S = 10.0
RETRY_AFTER_CAP_S = 60.0    # أكثر من هذا للفجوة الواحدة = نتوقف ونقول للمستخدم متى يحاول
MAX_TIMEOUT_RETRIES = 3
UNREACHABLE_WINDOW_S = 3600.0
UNREACHABLE_GAP_CAP_S = 30.0
RETRY_STATUSES = {429, 500, 502, 503, 504, 529}

OFFLINE_MSG = ("لا اتصال بالإنترنت على هذا الجهاز (أو لا يصل إلى عنوان المزوّد)، فلم يصل الطلب إلى المحرك. "
               "أعد المحاولة حين يعود الاتصال.")
OFFLINE_LONG_MSG = "انتظرنا عودة الاتصال بالإنترنت نحو ساعة دون جدوى، فتوقفت المهمة. أعدها حين يعود الاتصال."


@dataclass
class Outcome:
    value: object = None
    attempts: int = 1
    waited_s: float = 0.0
    reasons: list[str] = field(default_factory=list)


def classify(err: Exception) -> str:
    """نوع العطل: rate | server | timeout | network | unreachable | proxy | cert | client | other."""
    if isinstance(err, ProviderError):
        return err.kind or "other"
    if isinstance(err, httpx.ProxyError):
        return "proxy"
    if isinstance(err, httpx.TimeoutException):
        return "timeout"
    e: BaseException | None = err
    seen = 0
    while e is not None and seen < 8:
        if isinstance(e, socket.gaierror):
            return "unreachable"
        if isinstance(e, OSError) and e.errno in (errno.ENETUNREACH, errno.EHOSTUNREACH, errno.ENETDOWN):
            return "unreachable"
        e = e.__cause__ or e.__context__
        seen += 1
    low = f"{err.__class__.__name__}: {err}".lower()
    if "certificate" in low or "ssl" in low:
        return "cert"
    if any(x in low for x in ("name or service not known", "nodename nor servname", "getaddrinfo", "name resolution",
                              "temporary failure in name", "no address associated", "11001", "11004",
                              "network is unreachable", "no route to host", "10051", "10065")):
        return "unreachable"
    if isinstance(err, (httpx.TransportError,)) or any(x in low for x in ("refused", "reset", "10054", "10061")):
        return "network"
    return "other"


def retry_after_s(headers: httpx.Headers | dict | None, now: float | None = None) -> float | None:
    """ثوانٍ من «retry-after-ms» أو «retry-after» (ثوانٍ أو تاريخ HTTP)."""
    if not headers:
        return None
    h = {k.lower(): v for k, v in dict(headers).items()}
    try:
        if h.get("retry-after-ms"):
            return max(0.0, float(h["retry-after-ms"]) / 1000)
        v = h.get("retry-after")
        if not v:
            return None
        try:
            return max(0.0, float(v))
        except ValueError:
            d = parsedate_to_datetime(v)
            return max(0.0, d.timestamp() - (now if now is not None else time.time()))
    except (TypeError, ValueError):
        return None


def _gap(n: int, rnd: Callable[[], float], cap: float) -> float:
    """الفجوة قبل الإعادة رقم n (1، 2، ...): 2، 4، 8، 10، 10... مع تذبذب ±20٪، لا تتجاوز الحد."""
    base = min(BASE_S * (2 ** (n - 1)), cap)
    return min(cap, base * (0.8 + 0.4 * rnd()))


def _minutes_ar(s: float) -> str:
    m = max(1, round(s / 60))
    return "دقيقة واحدة" if m == 1 else "دقيقتين" if m == 2 else f"{m} دقائق" if m <= 10 else f"{m} دقيقة"


def run(fn: Callable[[int], object], *, background: bool = False,
        sleep: Callable[[float], None] = time.sleep, clock: Callable[[], float] = time.monotonic,
        rnd: Callable[[], float] = random.random, may_retry: Callable[[], bool] | None = None,
        on_wait: Callable[[int, int, float, str], None] | None = None,
        device_online: Callable[[], bool] | None = None, max_attempts: int = MAX_ATTEMPTS) -> Outcome:
    """يستدعي fn(رقم الاستدعاء) ويعيد المحاولة حسب القواعد أعلاه. يرفع ProviderError بعد الاستسلام،
    وفيه err.attempts (كل الاستدعاءات). on_wait(المحاولة القادمة، الحد، ثواني الانتظار، السبب).
    attempt يعدّ المحاولات العادية (حدها max_attempts)؛ انتظار عودة الشبكة لا يُنقصها."""
    start = clock()
    calls, attempt, retries, timeouts, waited = 0, 0, 0, 0, 0.0
    reasons: list[str] = []
    unreachable_n = 0
    while True:
        attempt += 1
        calls += 1
        try:
            return Outcome(fn(calls), calls, waited, reasons)
        except (ProviderError, httpx.HTTPError, OSError) as err:
            kind = classify(err)
            perr = err if isinstance(err, ProviderError) else ProviderError(
                f"تعذّر الاتصال بالمحرك: {err.__class__.__name__}", kind=kind)

            def give_up(msg: str | None = None, e: ProviderError = perr) -> ProviderError:
                out = ProviderError(msg, kind=e.kind, status=e.status) if msg else e
                out.attempts = calls
                return out

            if kind == "unreachable":
                online = device_online() if (background and device_online) else False
                if not background:
                    raise give_up(OFFLINE_MSG) from None
                if not online:  # الجهاز نفسه منقطع: ميزانية خاصة طويلة لا تُنقص المحاولات العادية
                    if clock() - start >= UNREACHABLE_WINDOW_S:
                        raise give_up(OFFLINE_LONG_MSG) from None
                    if may_retry is not None and not may_retry():
                        raise give_up() from None
                    unreachable_n += 1
                    delay = _gap(unreachable_n, rnd, UNREACHABLE_GAP_CAP_S)
                    reasons.append(kind)
                    if on_wait:
                        on_wait(attempt + 1, 0, delay, kind)
                    sleep(delay)
                    waited += delay
                    attempt -= 1  # لا تُحسب من المحاولات العشر
                    continue
                kind = "network"  # الجهاز متصل والمزوّد وحده لا يُحل اسمه: عطل عادي
            if kind not in ("rate", "server", "timeout", "network"):
                raise give_up() from None
            if kind == "timeout":
                timeouts += 1
                if timeouts > MAX_TIMEOUT_RETRIES:
                    raise give_up() from None
            if attempt >= max_attempts:
                from marsad.core.arabic import count_ar

                raise give_up(f"{perr} — بعد {count_ar(calls, ('محاولة', 'محاولتين', 'محاولات', 'محاولة', True))}") from None
            ra = perr.retry_after
            if ra is not None and ra > RETRY_AFTER_CAP_S:
                raise give_up(f"المزوّد مشغول ويطلب الانتظار نحو {_minutes_ar(ra)} قبل المحاولة. "
                              f"أعد المحاولة بعد ذلك. ({perr})") from None
            if may_retry is not None and not may_retry():
                raise give_up() from None
            retries += 1
            delay = _gap(retries, rnd, GAP_CAP_S)
            if ra is not None:
                delay = max(delay, ra)
            reasons.append(kind)
            if on_wait:
                on_wait(attempt + 1, max_attempts, delay, kind)
            sleep(delay)
            waited += delay


def waiting_text(attempt: int, total: int, kind: str) -> str:
    if kind == "unreachable" or total == 0:
        return "ينتظر عودة الاتصال بالإنترنت…"
    return f"ينتظر المزوّد… (المحاولة {attempt} من {total})"


def retries_text(attempts: int) -> str:
    """«أعيدت المحاولة N مرات» بصياغة عربية سليمة للعدد."""
    n = max(0, attempts - 1)
    if n == 0:
        return ""
    if n == 1:
        return "أعيدت المحاولة مرة واحدة"
    if n == 2:
        return "أعيدت المحاولة مرتين"
    if n <= 10:
        return f"أعيدت المحاولة {n} مرات"
    return f"أعيدت المحاولة {n} مرة"
