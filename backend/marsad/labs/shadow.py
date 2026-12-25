"""«أين قد تكون الصورة؟»: حلقة الأماكن الممكنة من ظل جسم معروف الطول وساعة التقاط معروفة (عكس حساب الشمس).

ارتفاع الشمس = arctan(طول الجسم ÷ طول ظله). عند لحظة واحدة (بالتوقيت العالمي) كل مكان على الأرض يرى الشمس بارتفاع
مختلف؛ الأماكن التي ترى الارتفاع نفسه تشكّل حلقة. صورتان في وقتين مختلفين تتقاطع حلقتاهما في أماكن قليلة.
دون إنترنت: حساب الشمس نفسه في «الزمان والمكان»، والمدن من جدول صغير. الدرجة «مؤشر» دائمًا.
"""

from __future__ import annotations

import math
from datetime import datetime, timezone

from marsad.labs.place_time import sun_position

CITIES: list[tuple[str, float, float]] = [
    ("عمّان", 31.95, 35.93), ("إربد", 32.55, 35.85), ("الزرقاء", 32.07, 36.09), ("العقبة", 29.53, 35.01), ("الكرك", 31.18, 35.70),
    ("معان", 30.19, 35.73), ("المفرق", 32.34, 36.21), ("مادبا", 31.72, 35.79), ("جرش", 32.28, 35.90), ("عجلون", 32.33, 35.75),
    ("السلط", 32.04, 35.73), ("الطفيلة", 30.84, 35.60), ("القدس", 31.77, 35.21), ("غزة", 31.50, 34.47), ("رام الله", 31.90, 35.20),
    ("بيروت", 33.89, 35.50), ("دمشق", 33.51, 36.29), ("حلب", 36.20, 37.16), ("بغداد", 33.31, 44.37), ("البصرة", 30.51, 47.81),
    ("الرياض", 24.71, 46.68), ("جدة", 21.49, 39.19), ("تبوك", 28.38, 36.57), ("الكويت", 29.38, 47.99), ("الدوحة", 25.29, 51.53),
    ("أبوظبي", 24.45, 54.38), ("دبي", 25.20, 55.27), ("مسقط", 23.59, 58.41), ("المنامة", 26.23, 50.59), ("صنعاء", 15.37, 44.19),
    ("القاهرة", 30.04, 31.24), ("الإسكندرية", 31.20, 29.92), ("الخرطوم", 15.50, 32.56), ("طرابلس", 32.89, 13.19), ("تونس", 36.81, 10.18),
    ("الجزائر", 36.75, 3.06), ("الرباط", 34.02, -6.84), ("إسطنبول", 41.01, 28.98), ("أنقرة", 39.93, 32.86), ("طهران", 35.69, 51.39),
    ("أثينا", 37.98, 23.73), ("روما", 41.90, 12.50), ("جنوة", 44.41, 8.93), ("باريس", 48.86, 2.35), ("لندن", 51.51, -0.13),
    ("برلين", 52.52, 13.40), ("مدريد", 40.42, -3.70), ("موسكو", 55.76, 37.62), ("كراتشي", 24.86, 67.01), ("دلهي", 28.61, 77.21),
    ("نيويورك", 40.71, -74.01), ("لاغوس", 6.52, 3.38), ("نيروبي", -1.29, 36.82), ("جاكرتا", -6.21, 106.85),
]


def elevation_from_shadow(height: float, shadow: float) -> float:
    if height <= 0 or shadow <= 0:
        raise ValueError("اكتب طول الجسم وطول ظله بالوحدة نفسها (أرقام موجبة).")
    return math.degrees(math.atan(height / shadow))


def ring(when_utc: datetime, elevation: float, tol: float = 1.0, step: float = 1.0, azimuth: float | None = None,
         az_tol: float = 15.0) -> list[tuple[float, float]]:
    """نقاط (خط العرض، خط الطول) يرى فيها الراصد الشمس بالارتفاع نفسه (± tol) في تلك اللحظة.
    azimuth: اتجاه الشمس (عكس اتجاه الظل) إن عُرف شمال الصورة، فيضيق القوس."""
    when_utc = when_utc if when_utc.tzinfo else when_utc.replace(tzinfo=timezone.utc)
    pts = []
    lat = -60.0
    while lat <= 66.0:
        lon = -180.0
        while lon < 180.0:
            s = sun_position(lat, lon, when_utc)
            if abs(s["elevation"] - elevation) <= tol:
                if azimuth is None or abs((s["azimuth"] - azimuth + 180) % 360 - 180) <= az_tol:
                    pts.append((round(lat, 2), round(lon, 2)))
            lon += step
        lat += step
    return pts


def near_cities(pts: list[tuple[float, float]], km: float = 120.0) -> list[dict]:
    out = []
    for name, la, lo in CITIES:
        d = min((_km(la, lo, a, b) for a, b in pts), default=1e9)
        if d <= km:
            out.append({"name": name, "lat": la, "lon": lo, "km": round(d)})
    return sorted(out, key=lambda x: x["km"])


def _km(a1: float, o1: float, a2: float, o2: float) -> float:
    p1, p2 = math.radians(a1), math.radians(a2)
    dp, do = p2 - p1, math.radians(o2 - o1)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(do / 2) ** 2
    return 6371 * 2 * math.asin(min(1, math.sqrt(h)))


def locate(photos: list[dict]) -> dict:
    """photos: [{when_utc, height, shadow, azimuth?}] — صورة أو صورتان. يُرجع الحلقة أو تقاطعهما والمدن القريبة."""
    if not photos:
        raise ValueError("أضف صورة واحدة على الأقل.")
    rings = []
    for p in photos[:2]:
        el = elevation_from_shadow(float(p["height"]), float(p["shadow"]))
        if el <= 0.5:
            raise ValueError("الشمس شبه غائبة بهذه الأرقام: الظل أطول من أن يُحسب منه مكان.")
        rings.append({"elevation": round(el, 1), "points": ring(p["when_utc"], el, azimuth=p.get("azimuth"))})
    pts = rings[0]["points"]
    if len(rings) == 2:
        other = rings[1]["points"]
        pts = [a for a in pts if any(_km(a[0], a[1], b[0], b[1]) <= 150 for b in other)]
    return {"rings": [{"elevation": r["elevation"], "count": len(r["points"])} for r in rings], "points": pts[:3000],
            "cities": near_cities(pts)[:25], "grade": "مؤشر",
            "note": "حساب تقريبي (±1° في ارتفاع الشمس ≈ ±110 كم). قياس الظل على أرض مستوية وجسم عمودي؛ الميل يغيّر النتيجة. مؤشر فقط."}
