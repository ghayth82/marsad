"""البحث بالمعالم (r1 N13، اختياري ومتوقف افتراضيًا): «مسجد وبرج اتصالات ومحطة وقود ضمن 200 م».

يستورد المدير مستخرجًا صغيرًا من OpenStreetMap (الأردن والجوار، ملف .osm من Geofabrik أو GeoJSON)، فتُحفظ النقاط
المفيدة فقط في القاعدة نفسها، ويعمل البحث دون إنترنت. النتائج «مؤشر» بروابط OSM، والحكم للصحفي.
"""

from __future__ import annotations

import json
import math
import xml.etree.ElementTree as ET
from collections import defaultdict
from typing import IO

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from marsad.models.reach import OsmFeature

# اسم عربي ← (نوعنا، دالة تطابق وسوم OSM)
KINDS: dict[str, tuple[str, ...]] = {
    "mosque": ("مسجد", "جامع"), "church": ("كنيسة",), "mast": ("برج اتصالات", "برج", "صاري"), "fuel": ("محطة وقود", "محطة بنزين"),
    "hospital": ("مستشفى",), "school": ("مدرسة",), "university": ("جامعة",), "pharmacy": ("صيدلية",), "bank": ("بنك", "صراف"),
    "hotel": ("فندق",), "stadium": ("ملعب", "استاد"), "roundabout": ("دوار", "دوّار"), "bridge": ("جسر",), "water_tower": ("خزان ماء",),
    "police": ("مركز شرطة", "شرطة"), "mall": ("مول", "مركز تسوق"), "park": ("حديقة", "منتزه"), "monument": ("نصب", "تمثال", "معلم أثري"),
    "lighthouse": ("منارة",), "bus_station": ("مجمع باصات", "موقف حافلات"),
}
MAX_IMPORT = 400_000
MAX_RADIUS = 2000


def kind_of(tags: dict) -> str | None:
    a, mm, b = tags.get("amenity", ""), tags.get("man_made", ""), tags.get("building", "")
    if a == "place_of_worship":
        rel = tags.get("religion", "")
        return "mosque" if rel == "muslim" else "church" if rel == "christian" else None
    if mm in ("mast", "communications_tower") or (mm == "tower" and tags.get("tower:type") in ("communication", "")):
        return "mast"
    if mm == "water_tower":
        return "water_tower"
    if mm == "lighthouse":
        return "lighthouse"
    table = {"fuel": "fuel", "hospital": "hospital", "school": "school", "university": "university", "pharmacy": "pharmacy",
             "bank": "bank", "atm": "bank", "police": "police", "bus_station": "bus_station"}
    if a in table:
        return table[a]
    if tags.get("tourism") == "hotel":
        return "hotel"
    if tags.get("leisure") == "stadium" or b == "stadium":
        return "stadium"
    if tags.get("leisure") == "park":
        return "park"
    if tags.get("junction") == "roundabout":
        return "roundabout"
    if tags.get("bridge") == "yes" and tags.get("highway"):
        return "bridge"
    if tags.get("historic") in ("monument", "memorial") or tags.get("tourism") == "attraction":
        return "monument"
    if tags.get("shop") == "mall":
        return "mall"
    return None


def parse_kinds(q: str) -> list[str]:
    from marsad.text import normalize_ar

    n = normalize_ar(q or "")
    out = []
    for k, names in sorted(KINDS.items(), key=lambda x: -max(len(n) for n in x[1])):
        if any(normalize_ar(x) in n for x in names) and k not in out:
            out.append(k)
            for x in names:
                n = n.replace(normalize_ar(x), " ")
    return out


def import_file(db: Session, f: IO[bytes], name: str, replace: bool = True) -> dict:
    """يستورد العقد المفيدة من ملف OSM XML (والطرق بمركزها التقريبي) أو GeoJSON."""
    if replace:
        db.execute(delete(OsmFeature))
    n = 0
    rows: list[OsmFeature] = []

    def add(osm_id: str, kind: str, name_: str, lat: float, lon: float):
        nonlocal n
        rows.append(OsmFeature(osm_id=osm_id[:24], kind=kind, name=(name_ or "")[:200], lat=lat, lon=lon))
        n += 1
        if len(rows) >= 5000:
            db.add_all(rows)
            db.flush()
            rows.clear()

    if name.lower().endswith((".geojson", ".json")):
        d = json.load(f)
        for ft in d.get("features", [])[:MAX_IMPORT]:
            g, props = ft.get("geometry") or {}, ft.get("properties") or {}
            k = kind_of(props)
            if not k or g.get("type") != "Point":
                continue
            lon, lat = g["coordinates"][:2]
            add(str(props.get("@id") or props.get("id") or ""), k, props.get("name:ar") or props.get("name", ""), float(lat), float(lon))
    else:
        nodes: dict[str, tuple[float, float]] = {}
        for _ev, el in ET.iterparse(f, events=("end",)):
            if n >= MAX_IMPORT:
                break
            if el.tag == "node":
                lat, lon = float(el.get("lat")), float(el.get("lon"))
                tags = {t.get("k"): t.get("v") for t in el.findall("tag")}
                k = kind_of(tags) if tags else None
                if k:
                    add("n" + el.get("id", ""), k, tags.get("name:ar") or tags.get("name", ""), lat, lon)
                elif len(nodes) < 3_000_000:
                    nodes[el.get("id")] = (lat, lon)
                el.clear()
            elif el.tag == "way":
                tags = {t.get("k"): t.get("v") for t in el.findall("tag")}
                k = kind_of(tags) if tags else None
                if k:
                    pts = [nodes[r.get("ref")] for r in el.findall("nd") if r.get("ref") in nodes]
                    if pts:
                        add("w" + el.get("id", ""), k, tags.get("name:ar") or tags.get("name", ""),
                            sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts))
                el.clear()
            elif el.tag == "relation":
                el.clear()
    if rows:
        db.add_all(rows)
        db.flush()
    return {"imported": n}


def stats(db: Session) -> dict:
    rows = db.execute(select(OsmFeature.kind, func.count(OsmFeature.id)).group_by(OsmFeature.kind)).all()
    return {"total": sum(n for _k, n in rows), "kinds": {k: n for k, n in rows},
            "names": {k: v[0] for k, v in KINDS.items()}}


def _m(a1: float, o1: float, a2: float, o2: float) -> float:
    dy = (a2 - a1) * 111_320
    dx = (o2 - o1) * 111_320 * math.cos(math.radians((a1 + a2) / 2))
    return math.hypot(dx, dy)


def search(db: Session, q: str, radius: int = 200, limit: int = 30, bbox: tuple[float, float, float, float] | None = None) -> dict:
    kinds = parse_kinds(q)
    if not kinds:
        raise ValueError("اكتب معالم من القائمة، مثل: مسجد وبرج اتصالات ومحطة وقود.")
    radius = max(20, min(int(radius), MAX_RADIUS))
    counts = {k: db.scalar(select(func.count(OsmFeature.id)).where(OsmFeature.kind == k)) or 0 for k in kinds}
    if any(v == 0 for v in counts.values()):
        missing = [KINDS[k][0] for k, v in counts.items() if v == 0]
        return {"kinds": kinds, "results": [], "message": f"لا معالم من نوع: {'، '.join(missing)} في المستخرج المستورد."}
    anchor = min(kinds, key=lambda k: counts[k])  # أندر نوع أولًا
    others = [k for k in kinds if k != anchor]
    deg = radius / 111_320 * 1.5
    grid: dict[str, dict[tuple[int, int], list]] = {}
    for k in others:
        g = defaultdict(list)
        for f in db.scalars(select(OsmFeature).where(OsmFeature.kind == k)):
            g[(int(f.lat / deg), int(f.lon / deg))].append(f)
        grid[k] = g
    res = []
    q_anchor = select(OsmFeature).where(OsmFeature.kind == anchor)
    if bbox:
        s, w, n, e = bbox
        q_anchor = q_anchor.where(OsmFeature.lat.between(s, n), OsmFeature.lon.between(w, e))
    for a in db.scalars(q_anchor.limit(200_000)):
        near, ok = [], True
        ci, cj = int(a.lat / deg), int(a.lon / deg)
        for k in others:
            cand = [f for di in (-1, 0, 1) for dj in (-1, 0, 1) for f in grid[k].get((ci + di, cj + dj), [])]
            best = min(((f, _m(a.lat, a.lon, f.lat, f.lon)) for f in cand), key=lambda x: x[1], default=(None, 1e9))
            if best[0] is None or best[1] > radius:
                ok = False
                break
            near.append({"kind": KINDS[k][0], "name": best[0].name, "m": round(best[1])})
        if ok:
            res.append({"lat": round(a.lat, 6), "lon": round(a.lon, 6), "anchor": {"kind": KINDS[anchor][0], "name": a.name}, "near": near,
                        "osm": f"https://www.openstreetmap.org/?mlat={a.lat:.6f}&mlon={a.lon:.6f}#map=18/{a.lat:.6f}/{a.lon:.6f}",
                        "spread": max([x["m"] for x in near], default=0)})
            if len(res) >= limit * 4:
                break
    res.sort(key=lambda x: x["spread"])
    return {"kinds": [KINDS[k][0] for k in kinds], "radius": radius, "results": res[:limit], "grade": "مؤشر",
            "message": "" if res else "لا مكان في المستخرج تجتمع فيه هذه المعالم ضمن المسافة. وسّع المسافة أو غيّر المعالم.",
            "note": "بيانات OpenStreetMap قد تكون ناقصة أو قديمة. طابق المكان بعينك في الخريطة قبل أي استنتاج."}
