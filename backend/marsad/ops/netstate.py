"""حالة اتصال الجهاز بالإنترنت، و«اتصال محدود»، واستهلاك البيانات، وفرق ساعة الجهاز.

- «الجهاز دون إنترنت»: حين يفشل فحص مصدر بخطأ شبكة (لا اسم، لا اتصال، مهلة، وكيل) نفحص الاتصال نفسه بعناوين
  معروفة. إن لم يصل شيء فالجهاز هو المنقطع لا المصادر: لا تُعدّ أعطال المصادر، ويصل تنبيه واحد «لا اتصال
  بالإنترنت»، ويُعاد الفحص بمهلة تطول (1، 2، 5، 15 دقيقة). عند العودة: تنبيه واحد بالمدة وعدد المصادر، وتُفحص
  المصادر على دفعات خلال خمس دقائق، لا كلها في دقيقة واحدة.
- «اتصال محدود» (إنترنت من الهاتف أو باقة مدفوعة): إعداد يختاره المدير (تلقائي / مفعّل / متوقف). حين يعمل:
  إعادة فحص المواد للمرتبطة بشائعة أو تحقيق فقط، وبطلب مشروط، والمصادر أبطأ أربع مرات، ولا تنزيل نماذج.
- استهلاك البيانات: كل رد يقرؤه الرصد يُعدّ في الذاكرة، ويُضاف إلى عدّاد اليوم والشهر مرة كل دقيقة.
- ساعة الجهاز: ترويسة Date في ردود المواقع تقول الوقت الصحيح؛ فرق أكبر من دقيقتين يظهر شريطًا.
"""

from __future__ import annotations

import logging
import math
import os
import socket
import statistics
import threading
import time
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import urlparse

from sqlalchemy.orm import Session

log = logging.getLogger("marsad.net")

STATE_KEY = "net.state"
METERED_KEY = "net.metered"
USAGE_KEY = "net.usage"
SKEW_KEY = "net.clock_skew"
NETWORK_CODES = {"dns", "proxy", "refused", "timeout"}
BACKOFF_MIN = (1, 2, 5, 15)
PROBE_TTL_S = 60
CATCHUP_MIN = 5
METERED_MODES = {"auto": "تلقائي (يكتشفه الجهاز)", "on": "مفعّل", "off": "متوقف"}
SKEW_LIMIT_S = 120
# عناوين معروفة بالرقم (لا تحتاج اسمًا): أي واحد منها يصل = الجهاز متصل
PROBE_TARGETS = (("1.1.1.1", 443), ("8.8.8.8", 53), ("9.9.9.9", 443))


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(d: datetime | None) -> str | None:
    return d.isoformat(timespec="seconds") if d else None


def _dt(s) -> datetime | None:
    try:
        d = datetime.fromisoformat(s)
    except (TypeError, ValueError):
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def _get(db: Session, key: str, default):
    from marsad.models import SystemSetting

    row = db.get(SystemSetting, key)
    return default if row is None or row.value is None else row.value


def _put(db: Session, key: str, value) -> None:
    """إدراج أو تحديث بلا سباق: أربعة عمّال رصد يكتبون «net.state» أول مرة معًا (مفتاح مكرر في PostgreSQL)."""
    from marsad.core.settings_upsert import upsert

    upsert(db, key, value)


# ---------- هل الجهاز متصل؟ ----------

def _proxy_target() -> tuple[str, int] | None:
    for k in ("HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy"):
        v = os.environ.get(k)
        if v:
            p = urlparse(v if "://" in v else f"http://{v}")
            if p.hostname:
                return p.hostname, p.port or 8080
    return None


def probe(timeout: float = 3.0) -> bool:
    """يصل الجهاز إلى الإنترنت؟ عبر الوكيل إن ضُبط (الشبكات التي لا تخرج إلا منه)، وإلا عناوين معروفة بالرقم."""
    targets = [_proxy_target()] if _proxy_target() else list(PROBE_TARGETS)
    for host, port in targets:
        try:
            with socket.create_connection((host, port), timeout=timeout):
                return True
        except OSError:
            continue
    return False


PROBE = probe  # الاختبارات تستبدله

# ---------- ما تقوله فحوص المصادر نفسها ----------
# الوكيل الذي يصل، أو شبكة المقهى التي تقبل الاتصال ثم لا تمرّر شيئًا، يجعل probe() يقول «متصل» والإنترنت منقطع.
# فنعدّ نتائج فحوص المصادر في آخر دقيقتين (في الذاكرة): إن فشل 80% منها بأخطاء شبكة في خمسة مواقع مختلفة على الأقل
# فالجهاز هو المنقطع لا المواقع، دون أي خدمة خارجية.
SOURCES_WINDOW_S = 120
SOURCES_MIN_HOSTS = 5
SOURCES_FAIL_SHARE = 0.8
CANARY_SOURCES = 3  # في الانقطاع الذي كشفته المصادر: كم مصدرًا يُجرَّب عند كل موعد إعادة
_checks: list[tuple[float, str, bool]] = []
_checks_lock = threading.Lock()


def _host(url: str) -> str:
    try:
        return (urlparse(url).hostname or url or "").lower()
    except ValueError:
        return url or ""


def note_check(url: str, ok: bool, now_mono: float | None = None) -> None:
    """نتيجة فحص مصدر: نجح، أو فشل بخطأ شبكة (أخطاء الموقع نفسه، مثل 404، لا تُعدّ هنا)."""
    t = time.monotonic() if now_mono is None else now_mono
    with _checks_lock:
        _checks.append((t, _host(url), ok))
        cut = t - SOURCES_WINDOW_S
        while _checks and _checks[0][0] < cut:
            _checks.pop(0)
        del _checks[:-2000]


def sources_say_offline(now_mono: float | None = None) -> bool:
    t = time.monotonic() if now_mono is None else now_mono
    with _checks_lock:
        recent = [c for c in _checks if c[0] >= t - SOURCES_WINDOW_S]
    if not recent:
        return False
    failed = [c for c in recent if not c[2]]
    return len({c[1] for c in failed}) >= SOURCES_MIN_HOSTS and len(failed) / len(recent) >= SOURCES_FAIL_SHARE


def reset_checks() -> None:
    with _checks_lock:
        _checks.clear()


def state(db: Session) -> dict:
    return dict(_get(db, STATE_KEY, {}) or {})


def is_offline(db: Session) -> bool:
    return bool(state(db).get("offline_since"))


def network_error(err: Exception) -> bool:
    from marsad.monitor.fetch import FetchError

    return isinstance(err, FetchError) and err.status is None and err.code in NETWORK_CODES


def when_ar(db: Session, d: datetime) -> str:
    """«25/12/2026 14:05 بتوقيت عمّان»."""
    from marsad.core import exports
    from marsad.core.arabic import tz_ar

    tz = exports.context(db).tz
    return f"{exports.fmt_dt(d, tz)} بتوقيت {tz_ar(tz.key)}"


def _offline_text(db: Session, since: datetime) -> str:
    return (f"لا اتصال بالإنترنت على هذا الجهاز منذ {when_ar(db, since)}. أوقفنا عدّ أعطال المصادر حتى يعود الاتصال، "
            "ونعيد المحاولة وحدنا، فلن تصلك تنبيهات «توقف رصد المصدر» بسبب الانقطاع.")


def confirm_offline(db: Session, now: datetime | None = None) -> bool:
    """بعد خطأ شبكة في مصدر: هل الجهاز نفسه منقطع؟ (فحص واحد كل دقيقة على الأكثر)."""
    now = now or _now()
    st = state(db)
    if st.get("offline_since"):
        return True
    if sources_say_offline():
        _go_offline(db, st, now, reason="sources")
        return True
    last = _dt(st.get("probe_at"))
    if last and (now - last).total_seconds() < PROBE_TTL_S and st.get("probe_ok", True):
        return False
    ok = PROBE()
    st.update(probe_at=_iso(now), probe_ok=ok)
    if ok:
        _put(db, STATE_KEY, st)
        return False
    _go_offline(db, st, now)
    return True


def source_ok(db: Session, url: str, now: datetime | None = None) -> None:
    """فحص مصدر نجح: يُعدّ، وإن كان الجهاز «منقطعًا» فقد عاد الاتصال (أصدق من أي فحص آخر)."""
    note_check(url, True)
    if is_offline(db):
        _back_online(db, state(db), now or _now())


def _go_offline(db: Session, st: dict, now: datetime, reason: str = "probe") -> None:
    from marsad.models.engines import Notification

    st.update(offline_since=_iso(now), step=0, next_at=_iso(now + timedelta(minutes=BACKOFF_MIN[0])), catchup_until=None,
              reason=reason)
    _put(db, STATE_KEY, st)
    db.add(Notification(kind="device.offline", text=_offline_text(db, now)))
    log.warning("الجهاز دون إنترنت؛ أُوقف عدّ أعطال المصادر")


def tick(db: Session, now: datetime | None = None) -> str:
    """كل دقيقة (قبل جدولة الفحوص): «offline» = لا فحص الآن، «online» = متصل،
    «probe» = انقطاع كشفته المصادر والوكيل يصل: تُجرَّب بضعة مصادر (CANARY_SOURCES) فإن نجح واحد عاد الاتصال."""
    now = now or _now()
    st = state(db)
    if not st.get("offline_since"):
        return "online"
    nxt = _dt(st.get("next_at"))
    if nxt and now < nxt:
        return "offline"
    ok = PROBE()
    step = min(int(st.get("step", 0)) + 1, len(BACKOFF_MIN) - 1)
    if ok and st.get("reason") == "sources":
        reset_checks()
        st.update(step=step, next_at=_iso(now + timedelta(minutes=BACKOFF_MIN[step])), probe_at=_iso(now), probe_ok=True)
        _put(db, STATE_KEY, st)
        return "probe"
    if ok:
        _back_online(db, st, now)
        return "online"
    st.update(step=step, next_at=_iso(now + timedelta(minutes=BACKOFF_MIN[step])), probe_at=_iso(now), probe_ok=False)
    _put(db, STATE_KEY, st)
    return "offline"


def _back_online(db: Session, st: dict, now: datetime) -> None:
    from sqlalchemy import func, select

    from marsad.core.arabic import count_ar, duration_ar
    from marsad.models.engines import Notification
    from marsad.models.monitoring import Source

    since = _dt(st.get("offline_since")) or now
    n = db.scalar(select(func.count(Source.id)).where(Source.active.is_(True))) or 0
    reset_checks()
    st.update(offline_since=None, step=0, next_at=None, probe_at=_iso(now), probe_ok=True, reason=None,
              catchup_until=_iso(now + timedelta(minutes=CATCHUP_MIN)), last_outage={"from": _iso(since), "to": _iso(now)})
    _put(db, STATE_KEY, st)
    hours = (now - since).total_seconds() / 3600
    db.add(Notification(kind="device.online",
                        text=f"عاد الاتصال بالإنترنت بعد {duration_ar(hours)}؛ "
                             f"ستُفحص المصادر ({count_ar(n, 'source', zero='لا مصادر')}) على دفعات خلال الدقائق الخمس القادمة."))


def catchup_limit(db: Session, now: datetime | None = None) -> int | None:
    """بعد عودة الاتصال: كم مصدرًا يُفحص في هذه الدقيقة (None = بلا حد)."""
    now = now or _now()
    until = _dt(state(db).get("catchup_until"))
    if not until or now >= until:
        return None
    from sqlalchemy import func, select

    from marsad.models.monitoring import Source

    n = db.scalar(select(func.count(Source.id)).where(Source.active.is_(True))) or 0
    return max(1, math.ceil(n / CATCHUP_MIN))


# ---------- «اتصال محدود» ----------

_auto_cache: dict = {"at": 0.0, "value": False}


def _windows_metered() -> bool:
    """ويندوز يعرف إن كان الاتصال «محدودًا» (إنترنت الهاتف، باقة): NetworkCostType غير Unrestricted. مرة كل ربع ساعة."""
    if os.name != "nt":
        return False
    if time.monotonic() - _auto_cache["at"] < 900:
        return bool(_auto_cache["value"])
    import subprocess

    ps = ("[void][Windows.Networking.Connectivity.NetworkInformation,Windows.Networking.Connectivity,ContentType=WindowsRuntime];"
          "$p=[Windows.Networking.Connectivity.NetworkInformation]::GetInternetConnectionProfile();"
          "if($p){$p.GetConnectionCost().NetworkCostType}")
    value = False
    try:
        out = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps], capture_output=True, text=True,
                             timeout=8, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout.strip()
        value = out in ("Fixed", "Variable")
    except (OSError, subprocess.SubprocessError):
        value = False
    _auto_cache.update(at=time.monotonic(), value=value)
    return value


def metered_setting(db: Session) -> str:
    v = _get(db, METERED_KEY, {}) or {}
    mode = v.get("mode") if isinstance(v, dict) else None
    return mode if mode in METERED_MODES else "auto"


def metered(db: Session) -> bool:
    mode = metered_setting(db)
    if mode == "on":
        return True
    if mode == "off":
        return False
    return os.environ.get("MARSAD_NETWORK_METERED") == "1" or _windows_metered()


def set_metered(db: Session, mode: str, actor=None) -> None:
    from marsad.audit import record

    if mode not in METERED_MODES:
        raise ValueError("اختر: تلقائي أو مفعّل أو متوقف.")
    before = metered_setting(db)
    _put(db, METERED_KEY, {"mode": mode})
    record(db, actor, "net.metered", "setting", METERED_KEY, {"mode": before}, {"mode": mode})


METERED_SOURCE_FACTOR = 4


# ---------- استهلاك البيانات ----------

_bytes_lock = threading.Lock()
_pending = {"bytes": 0}


def count_bytes(n: int) -> None:
    with _bytes_lock:
        _pending["bytes"] += max(0, int(n))


def flush_usage(db: Session, now: datetime | None = None) -> int:
    """ما قرأه الرصد منذ آخر مرة يُضاف إلى عدّاد اليوم والشهر (بتوقيت غرفة الأخبار)."""
    with _bytes_lock:
        n, _pending["bytes"] = _pending["bytes"], 0
    if not n:
        return 0
    from zoneinfo import ZoneInfo

    from marsad.reports.core import schedule

    local = (now or _now()).astimezone(ZoneInfo(schedule(db)["tz"]))
    day, month = local.strftime("%Y-%m-%d"), local.strftime("%Y-%m")
    u = dict(_get(db, USAGE_KEY, {}) or {})
    if u.get("day") != day:
        u.update(day=day, day_bytes=0)
    if u.get("month") != month:
        u.update(month=month, month_bytes=0)
    u["day_bytes"] = int(u.get("day_bytes", 0)) + n
    u["month_bytes"] = int(u.get("month_bytes", 0)) + n
    _put(db, USAGE_KEY, u)
    return n


def usage(db: Session) -> dict:
    from marsad.core.arabic import size_ar

    u = dict(_get(db, USAGE_KEY, {}) or {})
    with _bytes_lock:
        extra = _pending["bytes"]
    d, m = int(u.get("day_bytes", 0)) + extra, int(u.get("month_bytes", 0)) + extra
    return {"day_bytes": d, "month_bytes": m, "day_ar": size_ar(d), "month_ar": size_ar(m)}


# ---------- ساعة الجهاز ----------

_skews: list[float] = []
_skew_lock = threading.Lock()


def note_date_header(value: str | None) -> None:
    """ترويسة Date من رد موقع: الفرق بينها وبين ساعة الجهاز (آخر 15 ردًا)."""
    if not value:
        return
    try:
        server = parsedate_to_datetime(value)
    except (TypeError, ValueError, IndexError):
        return
    if server is None or server.tzinfo is None:
        return
    with _skew_lock:
        _skews.append((_now() - server).total_seconds())
        del _skews[:-15]


def clock_skew_s() -> float | None:
    """الوسيط (موجب = ساعة الجهاز متقدمة). يحتاج خمسة ردود على الأقل."""
    with _skew_lock:
        vals = list(_skews)
    return statistics.median(vals) if len(vals) >= 5 else None


def clock(db: Session | None = None) -> dict:
    from marsad.core.arabic import duration_ar

    skew = clock_skew_s()
    if skew is None and db is not None:
        saved = _get(db, SKEW_KEY, None)
        skew = saved.get("skew_s") if isinstance(saved, dict) else None
    bad = skew is not None and abs(skew) > SKEW_LIMIT_S
    text = ""
    if bad:
        text = (f"ساعة الجهاز غير مضبوطة ({'متقدمة' if skew > 0 else 'متأخرة'} {duration_ar(abs(skew) / 3600)}). "
                "اضبطها من إعدادات ويندوز («التاريخ والوقت» ← «اضبط الوقت تلقائيًا»): أوقات الأدلة والسجل تعتمد عليها.")
    return {"skew_s": None if skew is None else round(skew), "bad": bad, "text": text}


def save_clock(db: Session) -> None:
    skew = clock_skew_s()
    if skew is not None:
        _put(db, SKEW_KEY, {"skew_s": round(skew), "at": _iso(_now())})


def summary(db: Session) -> dict:
    """لبطاقة «الاتصال» في «صحة النظام» وللشريط في الواجهة."""
    st = state(db)
    since = _dt(st.get("offline_since"))
    return {"offline": bool(since), "offline_since": _iso(since), "next_probe_at": st.get("next_at"),
            "last_outage": st.get("last_outage"), "metered": metered(db), "metered_mode": metered_setting(db),
            "metered_modes": METERED_MODES, "usage": usage(db), "clock": clock(db)}
