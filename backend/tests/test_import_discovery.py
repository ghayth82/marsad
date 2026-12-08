"""الاستيراد بالجملة يكتشف طريقة قراءة كل موقع (RSS قبل الصفحة) كما يفعل لصق رابط واحد،
و«افحص الرابط» ينبّه إلى أن المصدر مضاف من قبل ويعطي رابطه."""
from tests.test_monitoring import site  # noqa: F401 — الموقع المحلي نفسه


def _src(admin):
    return [s for o in admin.get("/api/outlets").json() for s in o["sources"]]


def test_preview_rows_import_discovers_rss(admin, site):  # noqa: F811
    p = admin.post("/api/sources/import/preview", data={"text": site.url}).json()
    row = p["rows"][0]
    assert row["kind"] == "page" and row["kind_given"] is False
    # الواجهة ترسل صفوف المعاينة كما هي (ومعها النوع المخمَّن «page»)
    r = admin.post("/api/sources/import", json={"rows": [{k: row[k] for k in ("line", "outlet", "url", "kind", "kind_given", "tags", "country")}]})
    assert r.json()["added"] == 1
    s = _src(admin)[0]
    assert s["kind"] == "rss" and s["read_url"].endswith("/feed.xml"), s  # اكتُشف في الخلفية بعد الاستيراد


def test_user_given_kind_is_kept(admin, site):  # noqa: F811
    admin.post("/api/sources/import", json={"rows": [{"line": 1, "url": site.url + "/", "kind": "page", "kind_given": True}]})
    assert _src(admin)[0]["kind"] == "page"


def test_discover_warns_duplicate(admin, site):  # noqa: F811
    assert "duplicate" not in admin.post("/api/sources/discover", json={"url": site.url}).json()
    admin.post("/api/sources", json={"url": site.url})
    d = admin.post("/api/sources/discover", json={"url": site.url}).json()
    assert d["duplicate"]["source_id"] and d["duplicate"]["outlet_id"]


def test_different_ports_are_different_sites():
    from marsad.monitor.discover import canonical_url

    assert canonical_url("http://127.0.0.1:8001/rss") != canonical_url("http://127.0.0.1:8002/rss")
    assert canonical_url("https://www.example.com:443/news/") == canonical_url("https://example.com/news")
