"""الترحيلات ذهابًا وإيابًا، واختبارات الحجم (علامة scale) بميزانيات وقت وذاكرة.

- ذهاب وإياب كل الترحيلات على القاعدة نفسها (SQLite، وPostgreSQL حين يُضبط MARSAD_TEST_DATABASE_URL).
- الحجم: جهة بأربعين ألف خبر (حد متغيرات SQL)، ونسخة يومية ونسخة ما قبل الترقية بذاكرة محدودة، وصفحة الترتيب
  والمواسم دون حساب كل شيء في كل طلب. تعمل في مهمة CI منفصلة: pytest -m scale.
"""

from __future__ import annotations

import os
import time
from datetime import datetime, timedelta, timezone

import pytest


def _roundtrip(engine) -> None:
    from alembic import command

    from marsad.migrate import _config, pending_diff

    for target, fn in (("head", command.upgrade), ("base", command.downgrade), ("head", command.upgrade)):
        with engine.begin() as conn:
            fn(_config(conn), target)
    assert pending_diff(engine) == []


def test_migrations_up_down_up_sqlite(tmp_path):
    from sqlalchemy import create_engine

    _roundtrip(create_engine(f"sqlite:///{tmp_path / 'rt.db'}"))


@pytest.mark.skipif(not (os.environ.get("MARSAD_TEST_DATABASE_URL") or "").startswith("postgresql"), reason="يحتاج PostgreSQL")
def test_migrations_up_down_up_postgres():
    from sqlalchemy import create_engine, text

    eng = create_engine(os.environ["MARSAD_TEST_DATABASE_URL"])
    with eng.begin() as conn:
        conn.execute(text("CREATE SCHEMA IF NOT EXISTS rt_check"))
    eng2 = create_engine(os.environ["MARSAD_TEST_DATABASE_URL"], connect_args={"options": "-csearch_path=rt_check,public"})
    try:
        _roundtrip(eng2)
    finally:
        eng2.dispose()
        with eng.begin() as conn:
            conn.execute(text("DROP SCHEMA rt_check CASCADE"))
        eng.dispose()


@pytest.mark.skipif(not (os.environ.get("MARSAD_TEST_DATABASE_URL") or "").startswith("postgresql"), reason="يحتاج PostgreSQL")
def test_concurrent_migrate_takes_one_lock(app_env):
    """الخادم والعامل يبدآن معًا: قفل الترحيل يجعل واحدًا يرحّل والآخر ينتظر، دون أخطاء «موجود مسبقًا»."""
    import threading

    from marsad.db import init_engine, migrate
    from marsad.migrate import current_revision, head_revision

    eng = init_engine()
    errors = []

    def go():
        try:
            migrate()
        except Exception as e:  # noqa: BLE001 — يُجمع للفحص
            errors.append(e)

    ts = [threading.Thread(target=go) for _ in range(3)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    assert not errors and current_revision(eng) == head_revision()


# ---------- الحجم ----------

def _seed(n_items: int, outlet_id: int = 1, n_outlets: int = 1, text_len: int = 600):
    """مواد كثيرة بإدخال مباشر (ثوانٍ لا دقائق)."""
    from sqlalchemy import insert

    from marsad.db import get_engine
    from marsad.models.monitoring import Item, Outlet, Source

    eng = get_engine()
    now = datetime.now(timezone.utc)
    body = ("وقال المتحدث باسم الوزارة إن الخطة الجديدة تشمل المحافظات كلها. " * 20)[:text_len]
    with eng.begin() as conn:
        conn.execute(insert(Outlet), [{"id": i, "name": f"جهة {i}", "kind": "news"} for i in range(1, n_outlets + 1)])
        conn.execute(insert(Source), [{"id": i, "outlet_id": i, "url": f"https://o{i}.example/feed", "kind": "rss"}
                                      for i in range(1, n_outlets + 1)])
        rows = []
        for k in range(n_items):
            oid = outlet_id if n_outlets == 1 else 1 + k % n_outlets
            rows.append({"source_id": oid, "outlet_id": oid, "url": f"https://o{oid}.example/n/{k}", "title": f"خبر رقم {k} عن الخطة",
                         "text": body, "captured_at": now - timedelta(minutes=k), "published_at": now - timedelta(minutes=k),
                         "norm": "", "content_hash": str(k), "media": [], "meta": {}})
            if len(rows) == 5000:
                conn.execute(insert(Item), rows)
                rows = []
        if rows:
            conn.execute(insert(Item), rows)


@pytest.mark.scale
def test_outlet_card_with_40k_items_has_no_sql_variable_limit(admin):
    _seed(40_000)
    t = time.monotonic()
    r = admin.get("/api/ratings/outlets/1")
    assert r.status_code == 200, r.text[:300]
    assert r.json()["items"] == 40_000
    assert time.monotonic() - t < 120
    assert len(r.content) < 2_000_000  # الأمثلة محدودة: الرد لا يكبر بعدد الأخبار


@pytest.mark.scale
def test_ranking_reads_snapshots_and_stays_bounded(admin):
    from marsad.api.ratings import LIVE_LIMIT

    _seed(20_000, n_outlets=LIVE_LIMIT + 70, text_len=300)
    t = time.monotonic()
    r = admin.get("/api/ratings").json()
    assert time.monotonic() - t < 20  # لا يحسب مئة جهة في الطلب: «لم تُحسب بعد» مع «احسب الكل الآن»
    assert r["pending_total"] == LIVE_LIMIT + 70 and not r["rows"]
    from marsad.api.ratings import daily_snapshots
    from marsad.db import get_db

    db = next(get_db())
    assert daily_snapshots(db) == LIVE_LIMIT + 70
    db.close()
    t = time.monotonic()
    r = admin.get("/api/ratings", params={"limit": 50}).json()
    assert time.monotonic() - t < 10 and len(r["rows"]) == 50 and r["has_more"] and r["total"] == LIVE_LIMIT + 70


@pytest.mark.scale
def test_backup_and_premigration_copy_memory_bounded(admin, tmp_path):
    """نسخة 50 ألف خبر (نحو 60 ميغابايت نصًا) لا تحمّل الجداول كاملة: ذروة الذاكرة أقل من 400 ميغابايت (tracemalloc
    لا يرى ذاكرة scrypt، فالحد هنا على ما يحجزه بايثون) وأصغر بكثير من حجم البيانات."""
    import tracemalloc

    from marsad import backups, transfer
    from marsad.db import get_engine

    _seed(50_000, text_len=1200)
    tracemalloc.start()
    r = backups.create_backup(get_engine(), ["db:monitor"], tmp_path / "pkg", "حجم", passphrase="عبارة مرور طويلة")
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert r["tables"] >= 50_000 and peak < 120 * 1024 * 1024, peak
    tracemalloc.start()
    transfer.export_bundle(get_engine(), tmp_path / "pre.marsad", "عبارة مرور طويلة", include_files=False)
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert peak < 120 * 1024 * 1024, peak
    v = backups.verify(r["file"], "عبارة مرور طويلة")
    assert v["rows"] >= 50_000


@pytest.mark.scale
def test_home_seasons_expected_cached(admin):
    _seed(20_000, text_len=300)
    t = time.monotonic()
    assert admin.get("/api/observatory/seasons/expected").status_code == 200
    first = time.monotonic() - t
    t = time.monotonic()
    assert admin.get("/api/observatory/seasons/expected").status_code == 200
    assert time.monotonic() - t < max(0.5, first / 3)  # الثاني من الذاكرة القصيرة
