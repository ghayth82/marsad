"""H5 (24 ديسمبر): أداء الإحصاءات والرادار — لوحات منفصلة، تفصيل بالمرجع، حساب مسبق للمحافظات،
ذاكرة قصيرة تُبطلها البيانات الجديدة، ومرشّح ترحيلات واحد."""

import sys
import time
from datetime import datetime, timedelta, timezone

import pytest

from tests.conftest import invite_user
from tests.test_stats import data  # noqa: F401  البيانات المعروفة نفسها

NOW = datetime.now(timezone.utc).replace(microsecond=0)


def _resolve(admin, name, drill, qs=None):
    """أرقام التفصيل كما تراها الواجهة: مباشرة أو بالمرجع."""
    if "ids" in drill:
        return drill["ids"]
    r = admin.get("/api/stats/rows", params={"kind": drill["kind"], "panel": name, "ref": drill["ref"], "n": drill["n"], **(qs or {"days": 30})})
    assert r.status_code == 200, r.text
    return [x["id"] for x in r.json()["rows"]]


def test_panels_match_full_dashboard(admin, data):  # noqa: F811
    full = admin.get("/api/stats", params={"days": 30}).json()
    for name in ("verification", "spread", "geography", "sources", "impact", "team"):
        p = admin.get(f"/api/stats/panel/{name}", params={"days": 30})
        assert p.status_code == 200, p.text
        j = p.json()
        assert j["can_team"] is True and "computed_at" in j and isinstance(j["cached"], bool)
        assert j["period"]["start"][:16] == full["period"]["start"][:16]
    v = admin.get("/api/stats/panel/verification", params={"days": 30}).json()["verification"]
    assert v["claims"]["n"] == full["verification"]["claims"]["n"]
    assert v["claims"]["drill"]["n"] == len(full["verification"]["claims"]["drill"]["ids"])
    assert _resolve(admin, "verification", v["decided"]["drill"]) == full["verification"]["decided"]["drill"]["ids"]
    assert admin.get("/api/stats/panel/nope").status_code == 404


def test_long_drill_lists_go_by_reference(admin, monkeypatch, data):  # noqa: F811
    from marsad.api import stats

    monkeypatch.setattr(stats, "INLINE", 0)  # كل قائمة بالمرجع
    full = admin.get("/api/stats", params={"days": 30}).json()
    g = admin.get("/api/stats/panel/geography", params={"days": 30, "fresh": 1}).json()["geography"]
    z = next(x for x in g["governorates"] if x["key"] == "الزرقاء")
    assert "ids" not in z["drill"] and z["drill"]["n"] == z["n"] > 0
    want = next(x for x in full["geography"]["governorates"] if x["key"] == "الزرقاء")["drill"]["ids"]
    assert _resolve(admin, "geography", z["drill"]) == want
    # رقم تغيّر منذ فتح الصفحة: رسالة واضحة لا قائمة خاطئة
    bad = admin.get("/api/stats/rows", params={"kind": "items", "panel": "geography", "ref": z["drill"]["ref"], "n": z["n"] + 5, "days": 30})
    assert bad.status_code == 409 and "حدّث الصفحة" in bad.json()["detail"]
    assert admin.get("/api/stats/rows", params={"kind": "items", "panel": "geography", "ref": 9999, "days": 30}).status_code == 409


def test_new_data_invalidates_cache_at_once(admin, data):  # noqa: F811
    from marsad.db import get_db
    from marsad.models.claims import Claim

    a = admin.get("/api/stats/panel/verification", params={"days": 30}).json()
    b = admin.get("/api/stats/panel/verification", params={"days": 30}).json()
    assert b["cached"] is True and b["verification"]["claims"]["n"] == a["verification"]["claims"]["n"]
    db = next(get_db())
    db.add(Claim(text="ادّعاء جديد عن الرواتب", first_seen_at=NOW - timedelta(hours=1)))
    db.commit()
    c = admin.get("/api/stats/panel/verification", params={"days": 30}).json()
    assert c["cached"] is False and c["verification"]["claims"]["n"] == a["verification"]["claims"]["n"] + 1
    assert admin.get("/api/stats/panel/verification", params={"days": 30, "fresh": 1}).json()["cached"] is False
    db.close()


def test_team_panel_needs_permission_and_hides_cost(admin, make_client, data):  # noqa: F811
    j, _ = invite_user(admin, make_client, "j5@example.com", ["journalist"])
    assert j.get("/api/stats/panel/verification").status_code == 200
    assert j.get("/api/stats/panel/team").status_code == 403
    assert j.get("/api/stats/rows", params={"kind": "claims", "panel": "team", "ref": 0}).status_code == 403
    ed, _ = invite_user(admin, make_client, "e5@example.com", ["editor"])
    t = ed.get("/api/stats/panel/team")
    assert t.status_code == 200 and "engine_cost_usd" not in t.json()["team"]  # الكلفة لمن يدير المحركات فقط
    assert admin.get("/api/stats/panel/team").json()["team"]["engine_cost_usd"] == 0.5


def test_facets_precompute_and_stay_correct(admin, data):  # noqa: F811
    from marsad.analytics import core
    from marsad.db import get_db
    from marsad.models.analytics import ItemFacet
    from marsad.models.monitoring import Item
    from marsad.monitor.service import content_hash
    from marsad.text import normalize_ar

    db = next(get_db())
    s, e = core.period(30)
    before = core.geography(db, s, e)
    n = core.refresh_facets(db)
    db.commit()
    assert n == db.query(Item).count() == db.query(ItemFacet).count()
    assert core.refresh_facets(db) == 0  # لا شيء جديد
    assert core.geography(db, s, e) == before
    # تعديل نص خبر: البصمة تتغير فيُحسب في وقته حتى قبل أن يعيد العامل حسابه
    it = db.query(Item).filter(Item.title.like("%الزرقاء%")).first()
    it.title, it.text = "حريق في الكرك", "اندلع حريق في الكرك"
    it.norm, it.content_hash = normalize_ar(f"{it.title} {it.text}"), content_hash(it.title, it.text)
    db.commit()
    g = {x["key"]: x for x in core.geography(db, s, e)["governorates"]}
    assert it.id in g["الكرك"]["drill"]["ids"] and it.id not in g["الزرقاء"]["drill"]["ids"]
    assert core.refresh_facets(db) == 1
    db.commit()
    assert db.get(ItemFacet, it.id).govs == "الكرك"
    db.close()  # لا معاملة مفتوحة تمنع تنظيف قاعدة PostgreSQL للاختبار التالي


def test_radar_cached_until_new_item(admin):
    from marsad.analytics import cache
    from marsad.claims import core
    from marsad.db import get_db
    from marsad.models.monitoring import Item, Outlet, Source

    db = next(get_db())
    o = Outlet(name="موقع الرادار")
    db.add(o)
    db.flush()
    s = Source(outlet_id=o.id, url="https://r.example/feed", kind="rss")
    db.add(s)
    db.flush()
    assert core.radar(db) == []
    for i in range(4):
        db.add(Item(source_id=s.id, outlet_id=o.id, url=f"https://r.example/{i}", title=f"انقطاع الكهرباء في الحي {i}",
                    captured_at=NOW - timedelta(minutes=10)))
    db.commit()
    rows = core.radar(db)  # خبر جديد: يُعاد الحساب فورًا
    assert any("الكهرباء" in r["label"] for r in rows)
    calls = []
    orig = core._radar
    core._radar = lambda *a: calls.append(1) or orig(*a)
    try:
        assert core.radar(db) == rows and not calls  # من الذاكرة
    finally:
        core._radar = orig
        db.close()
    cache.clear()


def test_one_migration_filter():
    from marsad import migrate

    for name in ("ix_items_when", "ix_items_title_trgm"):
        assert migrate.include_object(None, name, "index", True, None) is False
    assert migrate.include_object(None, "procrastinate_jobs", "table", True, None) is False
    assert migrate.include_object(None, "ix_claims_status", "index", True, object()) is True


def test_one_migration_filter_source():
    import inspect

    from marsad import migrate

    src = (migrate.MIGRATIONS / "env.py").read_text(encoding="utf-8")
    assert "from marsad.migrate import include_object" in src and "def include_object" not in src
    assert "ix_items_when" in inspect.getsource(migrate)


def test_new_indexes_exist(admin):
    from sqlalchemy import inspect

    from marsad.db import get_engine

    insp = inspect(get_engine())
    names = {i["name"] for t in ("claims", "notifications") for i in insp.get_indexes(t)}
    assert {"ix_claims_status", "ix_claims_first_item_id", "ix_claims_official_item_id", "ix_notifications_user_id"} <= names
    assert "item_facets" in insp.get_table_names()


@pytest.mark.perf
def test_stats_budget_with_thousands_of_items(admin):
    """ميزانية سخية (لا تتأثر بازدحام CI): 3000 خبر و300 ادّعاء، كل لوحة أقل من 3 ثوانٍ باردة، ومن الذاكرة أقل من نصف ثانية."""
    import hashlib
    import random

    from sqlalchemy import insert

    from marsad.analytics import cache
    from marsad.db import get_engine
    from marsad.models.claims import Claim, ClaimItem
    from marsad.models.monitoring import Item, Outlet, Source
    from marsad.text import normalize_ar

    rnd = random.Random(3)
    words = "الحكومة الصحة عمان الزرقاء إربد الكرك الوقود الكهرباء الرواتب حريق مستشفى منخفض جوي".split()
    eng = get_engine()
    with eng.begin() as c:
        c.execute(insert(Outlet), [{"name": f"جهة {i}", "kind": "news", "tags": [], "transparency": {}} for i in range(300)])
        oids = [r[0] for r in c.execute(Outlet.__table__.select().with_only_columns(Outlet.id))]
        c.execute(insert(Source), [{"outlet_id": o, "url": f"https://s{o}.test/rss", "kind": "rss", "tags": [], "meta": {}} for o in oids])
        srcs = [tuple(r) for r in c.execute(Source.__table__.select().with_only_columns(Source.id, Source.outlet_id))]
        rows = []
        for i in range(3000):
            sid, oid = rnd.choice(srcs)
            t = " ".join(rnd.choice(words) for _ in range(8))
            body = " ".join(rnd.choice(words) for _ in range(120))
            at = NOW - timedelta(minutes=rnd.randint(1, 60 * 24 * 25))
            rows.append({"source_id": sid, "outlet_id": oid, "url": f"https://x.test/{i}", "title": t, "text": body, "media": [],
                         "published_at": at, "captured_at": at, "status": "live", "meta": {}, "version": 1,
                         "content_hash": hashlib.sha256(body.encode()).hexdigest(), "norm": normalize_ar(f"{t} {body}")})
        c.execute(insert(Item), rows)
        iids = [r[0] for r in c.execute(Item.__table__.select().with_only_columns(Item.id))]
        c.execute(insert(Claim), [{"text": "ادعاء " + " ".join(rnd.choice(words) for _ in range(10)), "norm": "", "tags": [], "meta": {},
                                   "first_item_id": rnd.choice(iids), "first_seen_at": NOW - timedelta(days=rnd.randint(0, 20)),
                                   "created_at": NOW - timedelta(days=rnd.randint(0, 20)), "status": "new", "origin": "manual",
                                   "priority": "normal"} for _ in range(300)])
        cids = [r[0] for r in c.execute(Claim.__table__.select().with_only_columns(Claim.id))]
        pairs = {(rnd.choice(cids), rnd.choice(iids)) for _ in range(1500)}
        c.execute(insert(ClaimItem), [{"claim_id": a, "item_id": b, "score": 0.9, "kind": "appearance", "added_at": NOW} for a, b in pairs])
    cache.clear()
    for name in ("verification", "spread", "geography", "sources", "impact", "team"):
        t = time.time()
        r = admin.get(f"/api/stats/panel/{name}", params={"days": 30})
        cold = time.time() - t
        assert r.status_code == 200
        t = time.time()
        assert admin.get(f"/api/stats/panel/{name}", params={"days": 30}).json()["cached"] is True
        warm = time.time() - t
        # تحت قياس التغطية في CI يتباطأ كل سطر Python بضعفين أو ثلاثة: الحد نفسه مضاعفًا (على جهاز عادي نحو نصف ثانية)
        limit = 6 if "coverage" in sys.modules else 3
        assert cold < limit and warm < 0.5, (name, cold, warm)
    src = admin.get("/api/stats/panel/sources", params={"days": 30, "limit": 50}).json()["sources"]
    assert len(src["outlets"]) == 50 and src["total"] >= 250
    t = time.time()
    assert admin.get("/api/rumors/radar").status_code == 200
    assert time.time() - t < 3


def test_outlets_envelope_paging_and_ids(admin):
    from marsad.db import get_db
    from marsad.models.monitoring import Outlet

    db = next(get_db())
    db.add_all([Outlet(name=f"جهة {i:03d}") for i in range(25)])
    db.commit()
    db.close()
    p1 = admin.get("/api/outlets", params={"envelope": 1, "limit": 10, "offset": 0}).json()
    p3 = admin.get("/api/outlets", params={"envelope": 1, "limit": 10, "offset": 20}).json()
    assert p1["total"] == 25 and len(p1["outlets"]) == 10 and len(p3["outlets"]) == 5
    assert "sources" in p1["outlets"][0] and "items" in p1["outlets"][0]
    want = [p1["outlets"][2]["id"], p3["outlets"][0]["id"]]
    one = admin.get("/api/outlets", params={"envelope": 1, "ids": ",".join(map(str, want))}).json()
    assert sorted(o["id"] for o in one["outlets"]) == sorted(want) and one["total"] == 2
    assert isinstance(admin.get("/api/outlets").json(), list)  # دون envelope: الشكل القديم
    assert admin.get("/api/outlets", params={"ids": "x"}).status_code == 422


def test_request_memo_forgotten_after_write(admin, data):  # noqa: F811
    from marsad.analytics import core
    from marsad.db import get_db
    from marsad.models.claims import Claim

    db = next(get_db())
    s, e = core.period(30)
    n = len(core.claims_in(db, s, e))
    db.add(Claim(text="ادّعاء في الجلسة نفسها", first_seen_at=NOW - timedelta(hours=2)))
    db.commit()
    assert len(core.claims_in(db, s, e)) == n + 1
    db.close()
