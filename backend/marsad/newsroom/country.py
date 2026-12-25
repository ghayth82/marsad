"""«بلد غرفة الأخبار» (N11): حزمة لكل بلد (الأماكن، المواسم، الجهات الرسمية، هيئة الانتخابات، مصادر البداية).

الأردن الافتراضي والحزمة الكاملة الوحيدة. غيره قوالب يكملها المدير (تُحفظ تعديلاته في الإعدادات)، ويمكن أن تُضاف
حزم من المجتمع لاحقًا ملفَّ JSON في `newsroom/countries/`.
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from marsad.audit import record
from marsad.newsroom.common import NewsroomError
from marsad.rbac.service import get_setting, set_setting

DIR = Path(__file__).resolve().parent / "countries"
KEY = "newsroom.country"
EDITS = "newsroom.country_edits"  # {code: {places, electoral_body, official_bodies}}


@lru_cache(maxsize=1)
def packs() -> dict[str, dict]:
    return {f.stem: json.loads(f.read_text(encoding="utf-8")) for f in sorted(DIR.glob("*.json"))}


def code(db: Session) -> str:
    c = get_setting(db, KEY, "jo") or "jo"
    return c if c in packs() else "jo"


def pack(db: Session, c: str | None = None) -> dict:
    c = c or code(db)
    base = dict(packs()[c])
    edits = (get_setting(db, EDITS, {}) or {}).get(c) or {}
    base.update({k: v for k, v in edits.items() if k in ("places", "electoral_body", "official_bodies")})
    if c == "jo":
        from marsad.observatory.places import GOVERNORATES

        base["places"] = list(GOVERNORATES)
    from marsad.api.sources import SEED

    seeds = json.loads(SEED.read_text(encoding="utf-8"))
    base["seed_sources"] = [s for s in seeds if s.get("country") == base["name"]]
    return base


def choices() -> list[dict]:
    return [{"code": k, "name": p["name"], "complete": bool(p.get("complete"))} for k, p in packs().items()]


def choose(db: Session, actor, c: str) -> dict:
    if c not in packs():
        raise NewsroomError("بلد غير معروف")
    set_setting(db, KEY, c, actor)
    db.flush()
    return pack(db, c)


def save_edits(db: Session, actor, c: str, body: dict) -> dict:
    from marsad.text import clean_input

    if c not in packs():
        raise NewsroomError("بلد غير معروف")
    if c == "jo":
        raise NewsroomError("حزمة الأردن كاملة في البرنامج؛ عدّل المواسم والمصادر من صفحاتها.")
    places = [clean_input(str(x))[:80] for x in (body.get("places") or []) if str(x).strip()][:60]
    eb = body.get("electoral_body") or {}
    eb = {"name": clean_input(str(eb.get("name", "")))[:200], "website": clean_input(str(eb.get("website", "")))[:300]}
    if eb["website"] and not eb["website"].startswith(("https://", "http://")):
        raise NewsroomError("موقع الهيئة يبدأ بـ https://")
    off = [{"name": clean_input(str(o.get("name", "")))[:200], "website": clean_input(str(o.get("website", "")))[:300]}
           for o in (body.get("official_bodies") or [])[:30] if str(o.get("name", "")).strip()]
    all_ = dict(get_setting(db, EDITS, {}) or {})
    all_[c] = {"places": places, "electoral_body": eb, "official_bodies": off}
    set_setting(db, EDITS, all_, actor)
    db.flush()
    return pack(db, c)


def apply(db: Session, actor) -> dict:
    """يضيف إلى البرنامج ما في الحزمة: مواسم البلد (مرة واحدة لكل موسم) وهيئة الانتخابات والجهات الرسمية مصادر رسمية."""
    from marsad.models.monitoring import Outlet
    from marsad.models.observatory import SeasonRule

    p = pack(db)
    seasons = 0
    if isinstance(p.get("seasons"), list):
        have = set(db.scalars(select(SeasonRule.seeded)))
        for s in p["seasons"]:
            if s["seeded"] not in have:
                db.add(SeasonRule(name=s["name"], window=s["window"], topics=s["topics"], keywords=s["keywords"], seeded=s["seeded"]))
                seasons += 1
    outlets = 0
    for b in [p.get("electoral_body") or {}] + list(p.get("official_bodies") or []):
        if not b.get("name"):
            continue
        q = select(Outlet).where(Outlet.name == b["name"])
        if db.scalars(q).first() is None:
            db.add(Outlet(name=b["name"], kind="official", country=p["name"], website=b.get("website", ""),
                          tags=["رسمي"] + (["انتخابات"] if b is p.get("electoral_body") else [])))
            outlets += 1
    record(db, actor, "country.apply", "setting", KEY, None, {"country": p["code"], "seasons": seasons, "outlets": outlets})
    db.flush()
    return {"seasons": seasons, "outlets": outlets}


def electoral_body(db: Session) -> dict:
    p = pack(db)
    return {**(p.get("electoral_body") or {}), "country": p["name"]}
