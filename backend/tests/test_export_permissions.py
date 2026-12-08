"""التصدير يحتاج «تصدير البيانات»: تقييم المواقع، المصادر القديم، والأرشفة كتابة لا قراءة."""

from tests.conftest import invite_user

VIEW = ["monitor.view", "ratings.view", "sources.view", "stats.view"]


def test_viewer_cannot_export_or_archive(admin, make_client):
    assert admin.post("/api/admin/roles", json={"key": "viewer", "name_ar": "يقرأ فقط", "permissions": VIEW}).status_code == 200
    v, _ = invite_user(admin, make_client, "v@example.com", ["viewer"])
    j, _ = invite_user(admin, make_client, "j@example.com", ["journalist"])
    assert "ratings" not in v.get("/api/export/datasets").json()
    assert v.get("/api/export/ratings").status_code == 403
    assert v.get("/api/sources/export").status_code == 403
    assert v.post("/api/snapshots", json={"url": "https://example.com"}).status_code == 403
    assert "ratings" in admin.get("/api/export/datasets").json()
    assert admin.get("/api/export/ratings?fmt=csv").status_code == 200
    if "ratings.view" in j.get("/api/me").json()["access"]["effective"] and "data.export" not in j.get("/api/me").json()["access"]["effective"]:
        assert j.get("/api/export/ratings").status_code == 403


def test_impact_print_saves_no_file(admin):
    from marsad.core import paths

    root = paths.ensure_storage().root
    before = {p for p in root.rglob("*") if p.is_file()}
    assert admin.get("/api/stats/impact/print").status_code == 200
    after = {p for p in root.rglob("*") if p.is_file()}
    assert not [p for p in after - before if p.suffix == ".html"]
