"""«طقس ذلك اليوم» في مختبر المكان والوقت: هل أمطرت أو أثلجت فعلًا في المكان والتاريخ المدّعى؟

المصدران (قرار غيث D3):
- Open-Meteo (الافتراضي): مجاني دون مفتاح، أرشيف تاريخي من إعادة التحليل. شروطه: استخدام غير تجاري ونسبة المصدر (CC BY 4.0).
- Copernicus ERA5 (اختياري): يختاره المدير ويضيف مفتاح حسابه المجاني في Copernicus Climate Data Store. المفتاح يُحفظ مشفّرًا
  في الإعدادات مثل باقي المفاتيح، لا في الكود. طلبات ERA5 تُعالج في طابور عندهم، فقد تحتاج دقائق: يُحفظ رقم الطلب
  ويُسأل عنه ثانية بضغطة.

كل الطلبات عبر طبقة الجلب الآمنة، ودون اتصال تظهر رسالة واضحة. النتيجة «مؤشر قوي» حين تكون البيانات واضحة،
وتبقى بيانات شبكة (عشرة كيلومترات تقريبًا) لا محطة في الشارع نفسه.
"""

from __future__ import annotations

import csv
import io
import json
import zipfile
from datetime import date, datetime, timedelta

import httpx
from sqlalchemy.orm import Session

from marsad import crypto
from marsad.core.arabic import date_ar
from marsad.monitor import fetch
from marsad.rbac.service import get_setting, set_setting

SETTINGS = "weather.settings"
SOURCES = {
    "open-meteo": {
        "name": "Open-Meteo (أرشيف الطقس التاريخي)",
        "terms": "بيانات مجانية دون مفتاح للاستخدام غير التجاري، برخصة CC BY 4.0 مع ذكر المصدر «Weather data by Open-Meteo.com». "
                 "إن كانت مؤسستك تجارية فاختر ERA5 أو اشترك في خطة Open-Meteo التجارية بنفسك.",
        "url": "https://open-meteo.com/en/terms",
        "needs_key": False,
    },
    "era5": {
        "name": "Copernicus ERA5 (خدمة كوبرنيكوس لتغير المناخ)",
        "terms": "مجاني بحساب في Copernicus Climate Data Store وقبول رخصة مجموعة البيانات في موقعهم. يُذكر المصدر: "
                 "«Contains modified Copernicus Climate Change Service information». الطلب يدخل طابورهم وقد يأخذ دقائق.",
        "url": "https://cds.climate.copernicus.eu/how-to-api",
        "needs_key": True,
    },
}
OM_ARCHIVE = "https://archive-api.open-meteo.com/v1/archive"
OM_RECENT = "https://api.open-meteo.com/v1/forecast"
CDS = "https://cds.climate.copernicus.eu/api/retrieve/v1"
ERA5_DATASET = "reanalysis-era5-single-levels-timeseries"
GRADE_STRONG = "مؤشر قوي"
GRADE = "مؤشر"
CAUTION = ("البيانات لشبكة تقارب عشرة كيلومترات لا لمحطة في الشارع نفسه: مطر محلي قصير أو سيل من مكان آخر قد لا يظهر. "
           "قارن بنشرة دائرة الأرصاد وصور الأقمار الصناعية.")

# رموز الطقس WMO (Open-Meteo) بالعربية
WMO = {0: "صحو", 1: "صحو غالبًا", 2: "غائم جزئيًا", 3: "غائم", 45: "ضباب", 48: "ضباب متجمد", 51: "رذاذ خفيف", 53: "رذاذ", 55: "رذاذ كثيف",
       56: "رذاذ متجمد", 57: "رذاذ متجمد كثيف", 61: "مطر خفيف", 63: "مطر", 65: "مطر غزير", 66: "مطر متجمد", 67: "مطر متجمد غزير",
       71: "ثلج خفيف", 73: "ثلج", 75: "ثلج كثيف", 77: "حبيبات ثلج", 80: "زخات مطر خفيفة", 81: "زخات مطر", 82: "زخات مطر عنيفة",
       85: "زخات ثلج", 86: "زخات ثلج كثيفة", 95: "عاصفة رعدية", 96: "عاصفة رعدية مع برد", 99: "عاصفة رعدية مع برد كثيف"}


class WeatherError(ValueError):
    pass


# ---------- الإعدادات ----------

def settings(db: Session) -> dict:
    s = get_setting(db, SETTINGS, {}) or {}
    src = s.get("source") if s.get("source") in SOURCES else "open-meteo"
    return {"source": src, "sources": SOURCES, "era5_key": bool(s.get("era5_key")), "era5_masked": s.get("era5_masked", ""),
            "enabled": s.get("enabled", True)}


def save_settings(db: Session, actor, source: str | None = None, era5_key: str | None = None, enabled: bool | None = None) -> dict:
    s = dict(get_setting(db, SETTINGS, {}) or {})
    if source is not None:
        if source not in SOURCES:
            raise WeatherError("اختر مصدر الطقس من القائمة.")
        s["source"] = source
    if era5_key is not None:
        k = era5_key.strip()
        if k:
            if len(k) < 8 or len(k) > 200 or any(ch.isspace() for ch in k):
                raise WeatherError("مفتاح Copernicus غير صحيح: انسخه كما هو من صفحة حسابك في Climate Data Store.")
            s["era5_key"], s["era5_masked"] = crypto.encrypt(k), crypto.mask(k)
        else:
            s.pop("era5_key", None)
            s.pop("era5_masked", None)
    if enabled is not None:
        s["enabled"] = bool(enabled)
    if s.get("source") == "era5" and not s.get("era5_key"):
        raise WeatherError("لاستعمال ERA5 أضف مفتاح حسابك المجاني في Copernicus أولًا، أو أبقِ Open-Meteo.")
    set_setting(db, SETTINGS, s, actor)
    db.flush()
    return settings(db)


def _era5_key(db: Session) -> str:
    s = get_setting(db, SETTINGS, {}) or {}
    try:
        return crypto.decrypt(s["era5_key"]) if s.get("era5_key") else ""
    except ValueError:
        return ""


# ---------- المساعدة ----------

def _day(s: str) -> date:
    try:
        d = date.fromisoformat((s or "")[:10])
    except ValueError:
        raise WeatherError("اكتب التاريخ بصيغة يوم/شهر/سنة أو اختره من التقويم.") from None
    today = datetime.now().date()
    if d > today:
        raise WeatherError("التاريخ في المستقبل: لا طقس مسجّل بعد.")
    if d < date(1940, 1, 1):
        raise WeatherError("الأرشيف يبدأ من سنة 1940.")
    return d


def links(lat: float, lon: float, day: date) -> list[dict]:
    """روابط للمقارنة تُفتح بضغطة (لا يُجلب منها شيء آليًا)."""
    t0, t1 = (day - timedelta(days=3)).isoformat(), (day + timedelta(days=3)).isoformat()
    return [
        {"label": "نشرات دائرة الأرصاد الجوية الأردنية", "url": "https://jmd.gov.jo/ar"},
        {"label": "صور الأقمار الصناعية Sentinel للفيضانات والحرائق (Copernicus Browser)",
         "url": f"https://browser.dataspace.copernicus.eu/?zoom=12&lat={lat:.4f}&lng={lon:.4f}&fromTime={t0}T00:00:00.000Z&toTime={t1}T23:59:59.999Z"},
    ]


def _fmt(x: float | None, unit: str) -> str:
    return "غير متوفر" if x is None else f"{round(x, 1):g} {unit}"


def interpret(day: date, daily: dict, hourly: list[tuple[int, float]] | None, place: str, claimed_hour: int | None) -> dict:
    """يحوّل الأرقام إلى جملة ومؤشر. daily: precipitation, rain, snowfall, tmax, tmin, code."""
    p, snow = daily.get("precipitation"), daily.get("snowfall")
    where = place or "هذا المكان"
    when = date_ar(day)
    lines = []
    if p is None and snow is None:
        verdict, grade = "لا بيانات هطول لهذا اليوم في المصدر.", GRADE
    elif (p or 0) < 0.2 and (snow or 0) < 0.1:
        verdict, grade = f"لم يُسجَّل هطول يُذكر في {where} يوم {when}.", GRADE_STRONG
    elif (snow or 0) >= 0.5:
        verdict, grade = f"سُجّل تساقط ثلج في {where} يوم {when} ({_fmt(snow, 'سم')}).", GRADE_STRONG
    elif (p or 0) >= 10:
        verdict, grade = f"سُجّل مطر غزير في {where} يوم {when} ({_fmt(p, 'مم')}).", GRADE_STRONG
    else:
        verdict, grade = f"سُجّل هطول خفيف إلى متوسط في {where} يوم {when} ({_fmt(p, 'مم')}).", GRADE
    lines.append(f"مجموع الهطول: {_fmt(p, 'مم')}")
    if snow is not None:
        lines.append(f"الثلج: {_fmt(snow, 'سم')}")
    if daily.get("tmax") is not None:
        lines.append(f"الحرارة: العظمى {_fmt(daily.get('tmax'), '°م')}، الصغرى {_fmt(daily.get('tmin'), '°م')}")
    if daily.get("code") is not None:
        lines.append(f"الحالة الغالبة: {WMO.get(int(daily['code']), 'غير معروفة')}")
    at_hour = None
    if hourly and claimed_hour is not None:
        near = [v for h, v in hourly if abs(h - claimed_hour) <= 1]
        if near:
            at_hour = round(sum(near), 1)
            lines.append(f"الهطول بين الساعة {max(claimed_hour - 1, 0)} و{min(claimed_hour + 1, 23)}: {_fmt(at_hour, 'مم')}")
    wet_hours = [h for h, v in (hourly or []) if v >= 0.2]
    if wet_hours:
        lines.append(f"ساعات الهطول (بالتوقيت المحلي): {'، '.join(str(h) for h in wet_hours[:24])}")
    return {"verdict": verdict, "grade": grade, "lines": lines, "at_hour": at_hour, "wet_hours": wet_hours}


# ---------- Open-Meteo ----------

def _open_meteo(lat: float, lon: float, day: date, tz: str) -> tuple[dict, list[tuple[int, float]]]:
    recent = (datetime.now().date() - day).days <= 6  # الأرشيف يتأخر بضعة أيام: الأيام الأخيرة من الخدمة الأخرى
    base = OM_RECENT if recent else OM_ARCHIVE
    q = (f"{base}?latitude={lat:.4f}&longitude={lon:.4f}&start_date={day.isoformat()}&end_date={day.isoformat()}"
         "&daily=precipitation_sum,rain_sum,snowfall_sum,temperature_2m_max,temperature_2m_min,weather_code"
         f"&hourly=precipitation&timezone={tz}")
    r = fetch.get(q, check_robots=False, max_bytes=1024 * 1024)
    try:
        d = json.loads(r.text)
    except ValueError:
        raise WeatherError("رد خدمة الطقس غير مفهوم. حاول ثانية بعد قليل.") from None
    dl = d.get("daily") or {}

    def first(k):
        v = dl.get(k) or [None]
        return v[0]

    daily = {"precipitation": first("precipitation_sum"), "rain": first("rain_sum"), "snowfall": first("snowfall_sum"),
             "tmax": first("temperature_2m_max"), "tmin": first("temperature_2m_min"), "code": first("weather_code")}
    hr = d.get("hourly") or {}
    hourly = [(int(t[11:13]), float(v or 0)) for t, v in zip(hr.get("time") or [], hr.get("precipitation") or [])]
    return daily, hourly


# ---------- ERA5 (Copernicus) ----------

def _cds(method: str, path: str, key: str, body: dict | None = None) -> dict:
    """طلب إلى Copernicus بالمفتاح، دون تتبع أي إعادة توجيه (فلا يصل المفتاح إلى موقع آخر)."""
    url = f"{CDS}{path}"
    fetch.check_address(url)
    headers = {"PRIVATE-TOKEN": key, "Accept": "application/json"}
    try:
        with fetch._client() as c:
            r = c.request(method, url, headers=headers, json=body) if body is not None else c.request(method, url, headers=headers)
    except httpx.HTTPError as e:
        raise WeatherError(fetch.classify(e).message) from None
    if r.status_code in (401, 403):
        raise WeatherError("Copernicus رفض المفتاح، أو لم تقبل بعد رخصة ERA5 في موقعهم (صفحة مجموعة البيانات ← Licence).")
    if r.status_code >= 400:
        raise WeatherError(f"Copernicus لم يقبل الطلب (رمز الخطأ {r.status_code}). حاول لاحقًا.")
    try:
        return r.json()
    except ValueError:
        raise WeatherError("رد Copernicus غير مفهوم.") from None


def era5_submit(db: Session, lat: float, lon: float, day: date) -> str:
    key = _era5_key(db)
    if not key:
        raise WeatherError("مفتاح Copernicus غير مضاف. يضيفه المدير من «الإدارة ← طقس ذلك اليوم».")
    body = {"inputs": {"variable": ["total_precipitation", "snowfall", "2m_temperature"],
                       "location": {"longitude": round(lon, 3), "latitude": round(lat, 3)},
                       "date": [f"{day.isoformat()}/{day.isoformat()}"], "data_format": "csv"}}
    j = _cds("POST", f"/processes/{ERA5_DATASET}/execution", key, body)
    jid = j.get("jobID") or j.get("id")
    if not jid:
        raise WeatherError("لم يُعِد Copernicus رقم طلب.")
    return str(jid)


def era5_result(db: Session, job: str, tz: str) -> tuple[str, dict | None, list[tuple[int, float]]]:
    """(الحالة، الأرقام اليومية، الهطول بالساعة). الحالة: pending | done."""
    key = _era5_key(db)
    if not key:
        raise WeatherError("مفتاح Copernicus غير مضاف.")
    st = _cds("GET", f"/jobs/{job}", key)
    status = st.get("status")
    if status in ("accepted", "running"):
        return "pending", None, []
    if status != "successful":
        raise WeatherError("فشل طلب ERA5 عند Copernicus. أعد المحاولة أو استعمل Open-Meteo.")
    res = _cds("GET", f"/jobs/{job}/results", key)
    href = ((res.get("asset") or {}).get("value") or {}).get("href")
    if not href:
        raise WeatherError("لم يُعِد Copernicus رابط الملف.")
    raw = fetch.get(href, check_robots=False, max_bytes=8 * 1024 * 1024).content  # ملف النتيجة: دون المفتاح
    return ("done", *parse_era5(raw, tz))


def parse_era5(raw: bytes, tz: str) -> tuple[dict, list[tuple[int, float]]]:
    """CSV من ERA5 (وقد يأتي داخل ملف zip): valid_time, tp (متر), sf (متر ماء), t2m (كلفن)."""
    from zoneinfo import ZoneInfo

    if raw[:2] == b"PK":
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            name = next((n for n in z.namelist() if n.endswith(".csv")), None)
            if not name:
                raise WeatherError("ملف ERA5 لا يحوي جدولًا.")
            raw = z.read(name)
    rows = list(csv.DictReader(io.StringIO(raw.decode("utf-8", errors="replace"))))
    zone = ZoneInfo(tz)
    hourly, temps, tp, sf = [], [], 0.0, 0.0
    for r in rows:
        t = r.get("valid_time") or r.get("time") or r.get("date")
        if not t:
            continue
        try:
            when = datetime.fromisoformat(t.replace("Z", "+00:00"))
        except ValueError:
            continue
        if when.tzinfo is None:
            from datetime import timezone

            when = when.replace(tzinfo=timezone.utc)
        mm = float(r.get("tp") or 0) * 1000
        tp += mm
        sf += float(r.get("sf") or 0) * 1000  # متر ماء ← مم ماء؛ والثلج بالسنتيمتر يقارب مم الماء (كثافة عُشر)
        if r.get("t2m"):
            temps.append(float(r["t2m"]) - 273.15)
        hourly.append((when.astimezone(zone).hour, round(mm, 2)))
    daily = {"precipitation": round(tp, 1) if rows else None, "rain": None, "snowfall": round(sf, 1) if rows else None,
             "tmax": round(max(temps), 1) if temps else None, "tmin": round(min(temps), 1) if temps else None, "code": None}
    return daily, hourly


# ---------- الواجهة الواحدة ----------

def check(db: Session, lat: float, lon: float, day_s: str, tz: str = "Asia/Amman", claimed: str | None = None,
          place: str = "", job: str | None = None) -> dict:
    from marsad.labs import place_time as pt

    try:
        pt.check_coords(lat, lon)
        pt.zone(tz)
    except pt.PlaceTimeError as e:
        raise WeatherError(str(e)) from None
    day = _day(day_s)
    claimed_hour = None
    if claimed:
        try:
            claimed_hour = int(claimed.split("T")[-1][:2])
        except ValueError:
            claimed_hour = None
    cfg = settings(db)
    src = cfg["source"]
    base = {"source": src, "source_name": SOURCES[src]["name"], "terms": SOURCES[src]["terms"], "terms_url": SOURCES[src]["url"],
            "date": day.isoformat(), "date_ar": date_ar(day), "lat": lat, "lon": lon, "links": links(lat, lon, day), "caution": CAUTION}
    try:
        if src == "era5":
            jid = job or era5_submit(db, lat, lon, day)
            status, daily, hourly = era5_result(db, jid, tz)
            if status == "pending":
                return {**base, "status": "pending", "job": jid,
                        "message": "أُرسل الطلب إلى Copernicus وهو في طابورهم الآن. اضغط «اسأل ثانية» بعد دقيقة أو دقيقتين."}
        else:
            daily, hourly = _open_meteo(lat, lon, day, tz)
    except fetch.FetchError as e:
        offline = e.code in ("dns", "proxy", "timeout", "refused")
        return {**base, "status": "offline" if offline else "error",
                "message": ("لا اتصال بالإنترنت الآن، فلا نستطيع جلب طقس ذلك اليوم. افتح الروابط أدناه حين يعود الاتصال، أو حاول ثانية."
                            if offline else e.message)}
    res = interpret(day, daily or {}, hourly, place, claimed_hour)
    return {**base, "status": "ok", "daily": daily, **res}
