"""«أين ملفاتي؟» لكل مستخدم، والتصدير يقول أين حُفظت نسخته."""
from urllib.parse import unquote


def test_where_lists_content_folders_from_subdirs(admin):
    from marsad.core.paths import SUBDIRS

    j = admin.get("/api/storage/where").json()
    keys = [f["key"] for f in j["folders"]]
    assert "training" in keys and "foi" in keys and "archive" not in keys and "tmp" not in keys
    assert set(keys) == set(SUBDIRS) - {"archive", "logs", "uploads", "tmp", "models", "updates"}
    assert all(f["purpose"] for f in j["folders"])
    assert j["root"].startswith("/")


def test_where_needs_login(make_client):
    c = make_client()
    assert c.get("/api/storage/where").status_code == 401


def test_export_header_tells_saved_copy(admin):
    admin.post("/api/claims", json={"text": "ادّعاء للتصدير"})
    r = admin.get("/api/export/claims", params={"fmt": "xlsx"})
    assert r.status_code == 200
    saved = unquote(r.headers["X-Marsad-Saved"])
    assert saved.startswith("الشائعات والادعاءات/") and saved.endswith(".xlsx")
