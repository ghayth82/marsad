"""«المكان والوقت»: موقع الشمس محليًا دون شبكة، والأوقات المحتملة لصورة من اتجاه الظل وطوله.

الحساب بخوارزمية SunCalc (فلاديمير أغافونكين، مبنية على صيغ «علم الفلك» لجان ميوس)، مع تصحيح الانكسار
الجوي (صيغة سيمُندسون) كما يفعل حاسب NOAA، فالارتفاع المعروض هو «الظاهر» الذي يصنع الظل. الدقة نحو ربع
درجة، وهي أدق بكثير من قياس ظل في صورة.

النتيجة دائمًا «مؤشر (لا يكفي وحده للحكم)»: قياس الظل من صورة تقريبي، والشمال في الصورة قد يُخطأ، والمكان
والتاريخ قد يكونان غير ما يُقال. الحساب يُعرض كاملًا ليراجعه الصحفي، والقرار له.
"""

from __future__ import annotations

import math
import re
from datetime import date, datetime, timedelta, timezone
from urllib.parse import parse_qs, unquote, urlparse
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

RAD = math.pi / 180
J1970, J2000 = 2440588, 2451545
OBLIQUITY = RAD * 23.4397

GRADE = "مؤشر"
GRADE_TEXT = "مؤشر (لا يكفي وحده للحكم)"
DEFAULT_TZ = "Asia/Amman"

# دقة القياس من الصورة ← التسامح في اتجاه الظل (درجة) وفي ارتفاع الشمس المستنتج من طوله (درجة)
PRECISION = {"دقيق": (5.0, 2.0), "متوسط": (10.0, 4.0), "تقريبي": (20.0, 8.0)}

COMPASS = ["شمال", "شمال شرق", "شرق", "جنوب شرق", "جنوب", "جنوب غرب", "غرب", "شمال غرب"]


class PlaceTimeError(ValueError):
    pass


# ---------- SunCalc ----------

def _days(when: datetime) -> float:
    """أيام منذ J2000 (منتصف نهار 1 يناير 2000 بتوقيت غرينتش)."""
    when = when.astimezone(timezone.utc) if when.tzinfo else when.replace(tzinfo=timezone.utc)
    return when.timestamp() / 86400 - 0.5 + J1970 - J2000


def _sun_coords(d: float) -> tuple[float, float]:
    m = RAD * (357.5291 + 0.98560028 * d)  # الشذوذ المتوسط
    c = RAD * (1.9148 * math.sin(m) + 0.02 * math.sin(2 * m) + 0.0003 * math.sin(3 * m))
    lam = m + c + RAD * 102.9372 + math.pi  # الطول البروجي
    dec = math.asin(math.sin(OBLIQUITY) * math.sin(lam))
    ra = math.atan2(math.sin(lam) * math.cos(OBLIQUITY), math.cos(lam))
    return dec, ra


def refraction(h_deg: float) -> float:
    """تصحيح الانكسار الجوي بالدرجات (سيمُندسون)، يُضاف إلى الارتفاع الهندسي. تحت الأفق بكثير: صفر."""
    if h_deg < -1.0:
        return 0.0
    h = max(h_deg, -0.9)
    return 1.02 / math.tan(RAD * (h + 10.3 / (h + 5.11))) / 60


def sun_position(lat: float, lon: float, when: datetime) -> dict:
    """ارتفاع الشمس (الظاهر والهندسي) واتجاهها من الشمال باتجاه عقارب الساعة، واتجاه الظل وطوله لكل متر."""
    d = _days(when)
    phi, lw = RAD * lat, RAD * -lon
    dec, ra = _sun_coords(d)
    h = RAD * (280.16 + 360.9856235 * d) - lw - ra  # الزاوية الساعية
    alt = math.asin(math.sin(phi) * math.sin(dec) + math.cos(phi) * math.cos(dec) * math.cos(h))
    az_south = math.atan2(math.sin(h), math.cos(h) * math.sin(phi) - math.tan(dec) * math.cos(phi))
    true_alt = math.degrees(alt)
    app = true_alt + refraction(true_alt)
    az = (math.degrees(az_south) + 180) % 360
    return {"elevation": round(app, 3), "elevation_true": round(true_alt, 3), "azimuth": round(az, 3),
            "shadow_azimuth": round((az + 180) % 360, 3),
            "shadow_per_meter": round(1 / math.tan(RAD * app), 3) if app > 0 else None, "daylight": app > 0}


# ---------- الإدخال ----------

def zone(tz: str | None) -> ZoneInfo:
    try:
        return ZoneInfo((tz or DEFAULT_TZ).strip())
    except (ZoneInfoNotFoundError, ValueError):
        raise PlaceTimeError("المنطقة الزمنية غير معروفة. اختر من القائمة.") from None


def check_coords(lat: float, lon: float) -> None:
    if not (isinstance(lat, (int, float)) and isinstance(lon, (int, float))) or math.isnan(lat) or math.isnan(lon):
        raise PlaceTimeError("الإحداثيات غير صحيحة")
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise PlaceTimeError("الإحداثيات خارج حدودها: خط العرض بين -90 و90، وخط الطول بين -180 و180")


_NUM = r"[-+]?\d{1,3}(?:\.\d+)?"
_PAIR = re.compile(rf"({_NUM})\s*[,،\s]\s*({_NUM})")


def _pair(s: str) -> tuple[float, float] | None:
    m = _PAIR.search(s or "")
    if not m:
        return None
    lat, lon = float(m.group(1)), float(m.group(2))
    return (lat, lon) if -90 <= lat <= 90 and -180 <= lon <= 180 else None


def parse_location(text: str) -> tuple[float, float] | None:
    """إحداثيات من رابط خريطة (Google أو OpenStreetMap أو Apple) أو من رقمين مكتوبين «31.95, 35.93».
    الروابط المختصرة (goo.gl، maps.app) لا تُفتح هنا: لا اتصال بالشبكة."""
    t = unquote((text or "").strip())
    if not t:
        return None
    if not re.match(r"^[a-z]+://", t, re.I):
        return _pair(t) if re.fullmatch(rf"\s*{_NUM}\s*[,،\s]\s*{_NUM}\s*", t) else None
    u = urlparse(t)
    q = {k: v[0] for k, v in parse_qs(u.query).items()}
    full = t
    # Google: ‎!3dLAT!4dLNG (مكان محدد) أدق من ‎@LAT,LNG (مركز الخريطة)
    m = re.search(rf"!3d({_NUM})!4d({_NUM})", full)
    if m:
        return _pair(f"{m.group(1)},{m.group(2)}")
    if "mlat" in q and "mlon" in q:  # OpenStreetMap
        return _pair(f"{q['mlat']},{q['mlon']}")
    for key in ("q", "query", "ll", "sll", "daddr", "destination", "center", "coordinate", "near"):
        if key in q:
            p = _pair(q[key])
            if p:
                return p
    m = re.search(rf"@({_NUM}),({_NUM})", full)
    if m:
        return _pair(f"{m.group(1)},{m.group(2)}")
    m = re.search(rf"#map=\d+(?:\.\d+)?/({_NUM})/({_NUM})", full)  # OpenStreetMap
    if m:
        return _pair(f"{m.group(1)},{m.group(2)}")
    m = re.search(rf"/(?:place|search|dir)/({_NUM}),\s*({_NUM})", u.path)
    if m:
        return _pair(f"{m.group(1)},{m.group(2)}")
    return None


def osm_link(lat: float, lon: float) -> str:
    return f"https://www.openstreetmap.org/?mlat={lat:.6f}&mlon={lon:.6f}#map=17/{lat:.6f}/{lon:.6f}"


def compass_ar(deg: float) -> str:
    return COMPASS[int(((deg % 360) + 22.5) // 45) % 8]


def clock_ar(t: datetime) -> str:
    h = t.hour % 12 or 12
    return f"{h}:{t.minute:02d} {'ص' if t.hour < 12 else 'م'}"


# ---------- الأوقات المحتملة ----------

def _ang(a: float, b: float) -> float:
    return abs((a - b + 180) % 360 - 180)


def day_summary(lat: float, lon: float, day: date, tz: ZoneInfo, step: int = 1) -> dict:
    """الشروق والزوال والغروب بالتوقيت المحلي (بمسح دقيقة بدقيقة)."""
    start = datetime(day.year, day.month, day.day, tzinfo=tz)
    rise = sset = None
    noon, top = None, -90.0
    prev = None
    for k in range(0, 24 * 60, step):
        t = start + timedelta(minutes=k)
        s = sun_position(lat, lon, t)
        if prev is not None and not prev and s["daylight"]:
            rise = rise or t
        if prev and not s["daylight"]:
            sset = t
        if s["elevation"] > top:
            top, noon = s["elevation"], t
        prev = s["daylight"]
    return {"sunrise": clock_ar(rise) if rise else None, "noon": clock_ar(noon) if noon else None,
            "sunset": clock_ar(sset) if sset else None, "max_elevation": round(top, 1)}


def possible_times(lat: float, lon: float, day: date, tz: str | None = None, shadow_azimuth: float | None = None,
                   shadow_ratio: float | None = None, precision: str = "متوسط") -> dict:
    """الأوقات في ذلك اليوم التي يتفق فيها ظل الشمس مع الظل المقيس من الصورة.

    shadow_azimuth: اتجاه الظل من الشمال باتجاه عقارب الساعة (0 شمال، 90 شرق).
    shadow_ratio: طول الظل ÷ ارتفاع الجسم. منه ارتفاع الشمس = ظل التمام العكسي للنسبة.
    """
    check_coords(lat, lon)
    z = zone(tz)
    if shadow_azimuth is None and shadow_ratio is None:
        raise PlaceTimeError("أدخل اتجاه الظل أو طوله (أو كليهما) لنحسب الأوقات المحتملة")
    if shadow_azimuth is not None and not (0 <= shadow_azimuth <= 360):
        raise PlaceTimeError("اتجاه الظل بين 0 و360 درجة")
    if shadow_ratio is not None and not (0 < shadow_ratio <= 50):
        raise PlaceTimeError("طول الظل ÷ ارتفاع الجسم رقم موجب (مثال: 1 إذا كان الظل بطول الجسم)")
    az_tol, el_tol = PRECISION.get(precision, PRECISION["متوسط"])
    want_el = math.degrees(math.atan2(1, shadow_ratio)) if shadow_ratio is not None else None
    start = datetime(day.year, day.month, day.day, tzinfo=z)
    windows: list[dict] = []
    cur: dict | None = None
    for k in range(24 * 60):
        t = start + timedelta(minutes=k)
        s = sun_position(lat, lon, t)
        ok = s["daylight"]
        err = 0.0
        if ok and shadow_azimuth is not None:
            e = _ang(shadow_azimuth, s["shadow_azimuth"])
            ok, err = ok and e <= az_tol, err + e / az_tol
        if ok and want_el is not None:
            e = abs(want_el - s["elevation"])
            ok, err = ok and e <= el_tol, err + e / el_tol
        if ok:
            if cur is None:
                cur = {"start": t, "end": t, "best": t, "err": err, "sun": s}
                windows.append(cur)
            cur["end"] = t
            if err < cur["err"]:
                cur.update(best=t, err=err, sun=s)
        else:
            cur = None
    out = [{"start": w["start"].isoformat(), "end": w["end"].isoformat(), "best": w["best"].isoformat(),
            "start_ar": clock_ar(w["start"]), "end_ar": clock_ar(w["end"]), "best_ar": clock_ar(w["best"]),
            "sun": w["sun"]} for w in windows]
    return {"windows": out, "want_elevation": round(want_el, 1) if want_el is not None else None,
            "tolerance": {"azimuth": az_tol, "elevation": el_tol, "precision": precision if precision in PRECISION else "متوسط"},
            "day": day_summary(lat, lon, day, z)}


def compare(windows: list[dict], claimed: datetime | None, label: str) -> dict | None:
    """هل الوقت المدّعى (أو وقت EXIF) داخل أحد الأوقات المحتملة؟ وإن لم يكن: كم يبعد عن أقربها."""
    if claimed is None:
        return None
    if not windows:
        return {"label": label, "inside": False, "minutes": None,
                "text": f"الظل لا يتفق مع {label}"}
    best = None
    for w in windows:
        a, b = datetime.fromisoformat(w["start"]), datetime.fromisoformat(w["end"])
        if a <= claimed <= b + timedelta(seconds=59):
            return {"label": label, "inside": True, "minutes": 0,
                    "text": f"{label} ({clock_ar(claimed)}) يقع ضمن الأوقات المحتملة ({w['start_ar']} – {w['end_ar']})"}
        gap = min(abs((claimed - a).total_seconds()), abs((claimed - b).total_seconds())) / 60
        if best is None or gap < best[0]:
            best = (gap, w)
    gap, w = best
    mins = round(gap)
    from marsad.core.arabic import count_ar

    h, mm = divmod(mins, 60)
    span = (count_ar(mins, "minute", zero="أقل من دقيقة") if mins < 60
            else count_ar(h, "hour") + (f" و{count_ar(mm, 'minute')}" if mm else ""))
    return {"label": label, "inside": False, "minutes": mins,
            "text": f"{label} ({clock_ar(claimed)}) خارج الأوقات المحتملة؛ أقربها {w['start_ar']} – {w['end_ar']}، والفرق نحو {span}"}


def _local(s: str | None, z: ZoneInfo, field: str) -> datetime | None:
    if not s:
        return None
    try:
        d = datetime.fromisoformat(s.strip().replace("Z", "+00:00").replace(" ", "T"))
        if not 1900 <= d.year <= 2100:
            raise ValueError
        return d.astimezone(z) if d.tzinfo else d.replace(tzinfo=z)
    except (ValueError, OverflowError):
        raise PlaceTimeError(f"صيغة {field} غير صحيحة (السنة بين 1900 و2100)") from None


def analyze(lat: float, lon: float, day: str, tz: str | None = None, shadow_azimuth: float | None = None,
            shadow_ratio: float | None = None, precision: str = "متوسط", claimed: str | None = None,
            exif_time: str | None = None) -> dict:
    """الحساب الكامل كما يُعرض ويُرفق دليلًا: المدخلات، الأوقات المحتملة، المقارنة، وخطوات الحساب بالعربية."""
    z = zone(tz)
    try:
        d = date.fromisoformat((day or "").strip()[:10])
    except ValueError:
        raise PlaceTimeError("التاريخ غير صحيح. اكتبه يومًا/شهرًا/سنة من حقل التاريخ.") from None
    if not 1900 <= d.year <= 2100:
        raise PlaceTimeError("اختر تاريخًا بين سنة 1900 وسنة 2100.")
    r = possible_times(lat, lon, d, z.key, shadow_azimuth, shadow_ratio, precision)
    claimed_dt, exif_dt = _local(claimed, z, "الوقت المدّعى"), _local(exif_time, z, "وقت الالتقاط")
    comps = [c for c in (compare(r["windows"], claimed_dt, "الوقت المدّعى"),
                         compare(r["windows"], exif_dt, "وقت الالتقاط في بيانات الصورة")) if c]
    steps = [f"المكان: {lat:.5f}، {lon:.5f}؛ التاريخ {d.day}/{d.month}/{d.year}؛ المنطقة الزمنية {z.key}.",
             f"شروق الشمس {r['day']['sunrise'] or '—'}، الزوال {r['day']['noon'] or '—'}، الغروب {r['day']['sunset'] or '—'}؛ "
             f"أعلى ارتفاع للشمس {r['day']['max_elevation']}°."]
    if shadow_azimuth is not None:
        steps.append(f"اتجاه الظل المقيس {shadow_azimuth:g}° ({compass_ar(shadow_azimuth)})، فالشمس في الاتجاه المقابل "
                     f"{(shadow_azimuth + 180) % 360:g}°؛ التسامح ±{r['tolerance']['azimuth']:g}°.")
    if shadow_ratio is not None:
        steps.append(f"طول الظل ÷ ارتفاع الجسم = {shadow_ratio:g}، فارتفاع الشمس نحو {r['want_elevation']}° "
                     f"(ظل التمام العكسي)؛ التسامح ±{r['tolerance']['elevation']:g}°.")
    steps.append("مُسح اليوم دقيقة بدقيقة بحساب موقع الشمس (SunCalc مع تصحيح الانكسار الجوي)، وجُمعت الدقائق المتفقة.")
    if r["windows"]:
        steps.append("الأوقات المحتملة: " + "؛ ".join(f"{w['start_ar']} – {w['end_ar']} (أقربها {w['best_ar']})" for w in r["windows"]) + ".")
    else:
        steps.append("لا وقت في ذلك اليوم يتفق مع الظل المقيس.")
    if exif_dt is not None:
        steps.append("وقت الالتقاط في بيانات الصورة هو ساعة الجهاز، ويُفترض أنه بالمنطقة الزمنية المختارة.")
    summary = ("الأوقات المحتملة: " + "؛ ".join(f"{w['start_ar']} – {w['end_ar']}" for w in r["windows"])) if r["windows"] \
        else "لا وقت في ذلك اليوم يتفق مع الظل المقيس"
    return {"inputs": {"lat": lat, "lon": lon, "date": d.isoformat(), "tz": z.key, "shadow_azimuth": shadow_azimuth,
                       "shadow_ratio": shadow_ratio, "precision": r["tolerance"]["precision"],
                       "claimed": claimed_dt.isoformat() if claimed_dt else None, "exif_time": exif_dt.isoformat() if exif_dt else None},
            "windows": r["windows"], "day": r["day"], "want_elevation": r["want_elevation"], "tolerance": r["tolerance"],
            "comparisons": comps, "steps": steps, "summary": summary, "map": osm_link(lat, lon),
            "grade": GRADE, "grade_text": GRADE_TEXT,
            "caution": "قياس الظل من صورة تقريبي، واتجاه الشمال في الصورة قد يُخطأ، والمكان والتاريخ قد يكونان غير ما يُقال. "
                       "النتيجة مؤشر لا يكفي وحده للحكم، والقرار لك.",
            "method": "SunCalc (Agafonkin, after Meeus) + Saemundsson refraction; 1-minute scan"}
