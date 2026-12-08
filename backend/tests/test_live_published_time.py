"""شاشة الرصد: «اليوم/أمس/هذا الأسبوع» والترتيب حسب وقت النشر المعلن (وإن لم يُعلن فوقت الرصد)، لا وقت رصدنا.
خبر نُشر قبل أسبوع ورُصد اليوم لا يظهر في «اليوم» ولا في «آخر 24 ساعة»؛ و«حسب تاريخ الرصد» يبقى متاحًا.
يُفحص في القاعدة وفي Meilisearch (البديل الصغير في test_search_index)."""
from datetime import datetime, timedelta, timezone

import pytest

from tests.test_search_index import meili  # noqa: F401 — الأداة نفسها


def _seed():
    from marsad.db import get_db
    from marsad.models.monitoring import Item, Outlet, Source
    from marsad.text import normalize_ar
    from marsad import search

    db = next(get_db())
    o = Outlet(name="الموقع")
    db.add(o)
    db.flush()
    s = Source(outlet_id=o.id, url="https://site.example/", kind="rss", read_url="https://site.example/rss")
    db.add(s)
    db.flush()
    now = datetime.now(timezone.utc).replace(microsecond=0)
    rows = {
        # الاسم: (وقت النشر، وقت الرصد)
        "old_seen_today": (now - timedelta(days=7), now - timedelta(minutes=5)),
        "fresh": (now - timedelta(hours=1), now - timedelta(minutes=30)),
        "yesterday": (now - timedelta(days=1, hours=1), now - timedelta(minutes=20)),
        "no_pubtime": (None, now - timedelta(hours=2)),
    }
    ids = {}
    for name, (pub, cap) in rows.items():
        it = Item(source_id=s.id, outlet_id=o.id, url=f"https://site.example/{name}", title=f"خبر الحكومة {name}",
                  text="الحكومة", norm=normalize_ar(f"خبر الحكومة {name}"), published_at=pub, captured_at=cap,
                  content_hash=name)
        db.add(it)
        db.flush()
        ids[name] = it.id
    db.commit()
    search.index_items(list(db.query(Item)))
    db.close()
    return ids, now


@pytest.mark.parametrize("q", ["", "الحكومة"])
def test_db_filters_and_sorts_by_publication_time(admin, q):
    ids, now = _seed()
    day = (now - timedelta(hours=12)).isoformat()
    got = admin.get("/api/items", params={"q": q, "date_from": day}).json()
    names = {v: k for k, v in ids.items()}
    assert got["by"] == "published"
    assert [names[i["id"]] for i in got["items"]] == ["fresh", "no_pubtime"]
    # الكل: الأحدث نشرًا أولًا، والقديم الذي رُصد للتو في آخر القائمة
    allr = admin.get("/api/items", params={"q": q}).json()["items"]
    assert [names[i["id"]] for i in allr] == ["fresh", "no_pubtime", "yesterday", "old_seen_today"]
    # أمس
    y0, y1 = (now - timedelta(days=1, hours=6)).isoformat(), (now - timedelta(hours=12)).isoformat()
    ys = admin.get("/api/items", params={"q": q, "date_from": y0, "date_to": y1}).json()["items"]
    assert [names[i["id"]] for i in ys] == ["yesterday"]
    # حسب تاريخ الرصد: كل ما رُصد خلال الساعات الأخيرة، الأحدث رصدًا أولًا
    cap = admin.get("/api/items", params={"q": q, "date_from": day, "by": "captured"}).json()["items"]
    assert [names[i["id"]] for i in cap] == ["old_seen_today", "yesterday", "fresh", "no_pubtime"]
    assert admin.get("/api/items", params={"by": "x"}).status_code == 422


def test_meili_filters_and_sorts_by_publication_time(admin, meili):  # noqa: F811
    ids, now = _seed()
    names = {v: k for k, v in ids.items()}
    doc = meili.idx["items"][ids["no_pubtime"]]
    assert doc["when_ts"] == doc["captured_ts"]
    day = (now - timedelta(hours=12)).isoformat()
    got = admin.get("/api/items", params={"q": "الحكومة", "date_from": day}).json()
    assert got["engine"] == "meili"
    assert [names[i["id"]] for i in got["items"]] == ["fresh", "no_pubtime"]
    cap = admin.get("/api/items", params={"q": "الحكومة", "date_from": day, "by": "captured"}).json()["items"]
    assert [names[i["id"]] for i in cap] == ["old_seen_today", "yesterday", "fresh", "no_pubtime"]


def test_status_counts_new_by_publication_time(admin):
    _seed()
    st = admin.get("/api/monitor/status").json()
    assert st["items_24h"] == 2  # fresh + no_pubtime (لا وقت نشر: وقت الرصد)
    assert st["captured_24h"] == 4
