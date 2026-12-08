"""حاسبة الشمس والظل: موقع الشمس لمكان ووقت، واتجاه الظل وطوله، لمقارنته بما في الصورة.
(خوارزمية SunCalc مع تصحيح الانكسار؛ دقتها نحو ربع درجة، وهي كافية لمقارنة الظلال.)"""

from __future__ import annotations

from datetime import datetime, timezone


def sun_position(lat: float, lon: float, when: datetime) -> dict:
    """موقع الشمس بخوارزمية SunCalc مع تصحيح الانكسار (انظر place_time)؛ واجهة واحدة للحاسبتين."""
    from marsad.labs.place_time import sun_position as sp

    s = sp(lat, lon, when.astimezone(timezone.utc))
    return {"elevation": round(s["elevation"], 2), "azimuth": round(s["azimuth"], 2), "shadow_azimuth": round(s["shadow_azimuth"], 2),
            "shadow_per_meter": None if s["shadow_per_meter"] is None else round(s["shadow_per_meter"], 2), "daylight": s["daylight"]}


def check_shadow(lat: float, lon: float, when: datetime, shadow_azimuth: float | None = None,
                 shadow_ratio: float | None = None) -> dict:
    """يقارن ظلًا مقيسًا من الصورة (اتجاهه، ونسبة طوله لطول الجسم) بالمتوقع في الوقت المدّعى."""
    s = sun_position(lat, lon, when)
    out = {"sun": s, "notes": []}
    if not s["daylight"]:
        out["notes"].append("الشمس تحت الأفق في هذا الوقت: صورة بظلال شمسية لا تتفق مع الوقت المدّعى")
        out["consistent"] = shadow_azimuth is None and shadow_ratio is None
        return out
    ok = True
    if shadow_azimuth is not None:
        diff = abs((shadow_azimuth - s["shadow_azimuth"] + 180) % 360 - 180)
        out["azimuth_diff"] = round(diff, 1)
        if diff > 25:
            ok = False
            out["notes"].append(f"اتجاه الظل يختلف {diff:.0f}° عن المتوقع")
    if shadow_ratio is not None and s["shadow_per_meter"]:
        rel = abs(shadow_ratio - s["shadow_per_meter"]) / s["shadow_per_meter"]
        out["ratio_diff"] = round(rel, 2)
        if rel > 0.35:
            ok = False
            out["notes"].append(f"طول الظل يختلف {rel * 100:.0f}٪ عن المتوقع")
    out["consistent"] = ok
    return out
