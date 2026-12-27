"""«الإدارة» الجديدة (E5، الجولة الرابعة): «يحتاج انتباهك»، و«المزايا» التي يطفئها المدير ويرفضها الخادم نفسه،
وخطوات «الإعداد الأول» السبع بعدد واحد في كل مكان (r1 #14)، وروابط الإصلاح إلى الصفحات الجديدة."""

from __future__ import annotations

from tests.conftest import invite_user


def test_features_catalog_and_toggle_is_audited(admin):
    r = admin.get("/api/admin/features")
    assert r.status_code == 200, r.text
    keys = {f["key"] for f in r.json()["features"]}
    assert {"investigations", "training", "public_pages", "campaigns", "crisis", "field", "mcp", "agents", "partners",
            "desks_grants", "coalition"} <= keys
    assert all(f["enabled"] for f in r.json()["features"])  # تثبيت جديد: كل شيء يعمل

    r = admin.put("/api/admin/features/crisis", json={"enabled": False})
    assert r.status_code == 200, r.text
    assert "محفوظة" in r.json()["message"]
    assert "crisis" in r.json()["disabled"]
    rows = admin.get("/api/admin/audit?action=feature.disable").json()
    assert any(x["action"] == "feature.disable" and x["target"] == "ميزة «حدث جارٍ»" for x in rows)
    assert admin.put("/api/admin/features/nope", json={"enabled": False}).status_code == 404


def test_disabled_feature_is_refused_by_the_server_and_data_kept(admin):
    r = admin.post("/api/crisis", json={"title": "حريق في سوق تجريبي"})
    assert r.status_code in (200, 201), r.text
    assert admin.get("/api/crisis").status_code == 200
    admin.put("/api/admin/features/crisis", json={"enabled": False})
    r = admin.get("/api/crisis")
    assert r.status_code == 404
    assert r.json()["feature_off"] == "crisis"
    assert "الإدارة ← المزايا" in r.json()["detail"]
    assert r.headers.get("x-marsad-feature-off") == "crisis"
    # يعود كما كان، ببياناته
    admin.put("/api/admin/features/crisis", json={"enabled": True})
    r = admin.get("/api/crisis")
    assert r.status_code == 200
    assert "حريق في سوق تجريبي" in r.text


def test_me_reports_hidden_paths_for_the_menu(admin):
    admin.put("/api/admin/features/investigations", json={"enabled": False})
    admin.put("/api/admin/features/mcp", json={"enabled": False})
    acc = admin.get("/api/me").json()["access"]
    assert set(acc["features_off"]) == {"investigations", "mcp"}
    assert "/cases" in acc["features_hidden"] and "/story-builder" in acc["features_hidden"]
    assert "/foi" not in acc["features_hidden"]  # جهات الاتصال وطلبات المعلومات تبقى
    assert "/admin/connect/mcp" in acc["features_hidden"]
    assert admin.get("/api/cases").status_code == 404
    assert admin.get("/api/admin/mcp").status_code == 404
    # «المزايا» نفسها لا تُطفأ أبدًا
    assert admin.get("/api/admin/features").status_code == 200


def test_campaigns_off_keeps_rumor_return(admin):
    from marsad import features

    admin.put("/api/admin/features/campaigns", json={"enabled": False})
    assert features.feature_for_path("/api/campaigns") == "campaigns"
    assert features.feature_for_path("/api/campaigns/rumor-return") is None
    assert admin.get("/api/campaigns").status_code == 404


def test_public_pages_off_answers_plain_page(admin, make_client):
    admin.put("/api/admin/features/public_pages", json={"enabled": False})
    anon = make_client()
    r = anon.get("/public/check")
    assert r.status_code == 404
    assert "غير متاحة" in r.text
    assert "الإدارة" not in r.text  # الزائر لا يرى تعليمات داخلية


def test_only_admin_toggles_features_editor_sees_attention(admin, make_client):
    editor, _ = invite_user(admin, make_client, "ed@example.com", ["editor"])
    assert editor.put("/api/admin/features/crisis", json={"enabled": False}).status_code == 403
    r = editor.get("/api/admin/attention")
    assert r.status_code == 200, r.text
    keys = {c["key"] for c in r.json()["cards"]}
    assert "approvals" in keys
    assert "setup" not in keys and "backup" not in keys  # للمدير وحده
    assert r.json()["can_features"] is False
    journalist, _ = invite_user(admin, make_client, "jo@example.com", ["journalist"])
    assert journalist.get("/api/admin/attention").status_code == 403


def test_attention_for_admin_has_setup_backup_health(admin):
    r = admin.get("/api/admin/attention")
    assert r.status_code == 200, r.text
    cards = {c["key"]: c for c in r.json()["cards"]}
    assert {"setup", "backup", "health"} <= set(cards)
    assert cards["setup"]["to"] == "/admin/setup"
    assert "خطوات الإعداد" in cards["setup"]["text"] and "فحوص الجاهزية" in cards["setup"]["text"]
    assert cards["backup"]["to"].startswith("/admin/data/backup")
    levels = [c["level"] for c in r.json()["cards"]]
    assert levels == sorted(levels, key=lambda x: {"err": 0, "warn": 1, "ok": 2}[x])  # الأخطر أولًا


def test_attention_is_read_only(admin):
    from sqlalchemy import func, select

    from marsad.db import get_db
    from marsad.models import AuditLog, SystemSetting

    db = next(get_db())
    try:
        before = (db.scalar(select(func.count()).select_from(AuditLog)), db.scalar(select(func.count()).select_from(SystemSetting)))
    finally:
        db.close()
    assert admin.get("/api/admin/attention").status_code == 200
    db = next(get_db())
    try:
        after = (db.scalar(select(func.count()).select_from(AuditLog)), db.scalar(select(func.count()).select_from(SystemSetting)))
    finally:
        db.close()
    assert before == after


def test_setup_steps_are_seven_and_counted_once(admin):
    r = admin.get("/api/onboarding/readiness").json()
    assert len(r["steps"]) == 7
    assert [s["key"] for s in r["steps"]] == ["newsroom", "backup", "passphrase", "approvers", "sources", "country", "policy"]
    assert r["steps_done"] == sum(1 for s in r["steps"] if s["done"])
    # السياسة التحريرية تُعلَّم حين يفتحها المدير من الخطوة السابعة
    assert admin.post("/api/onboarding/ack", json={"key": "policy_seen"}).status_code == 200
    r2 = admin.get("/api/onboarding/readiness").json()
    assert next(s for s in r2["steps"] if s["key"] == "policy")["done"] is True
    assert r2["steps_done"] == r["steps_done"] + 1


def test_readiness_fix_links_point_to_new_admin_pages(admin):
    r = admin.get("/api/onboarding/readiness").json()
    fixes = {c["key"]: c["fix"] for c in r["checks"]}
    assert fixes["newsroom"] == "/admin/setup"
    assert fixes["backup_offdisk"] == "/admin/data/backup"
    assert fixes["approvers"] == "/admin/team/users"
    assert fixes["two_step"] == "/admin/security/login"
    assert fixes["transparency"] == "/admin/public/transparency"
    assert fixes["worker"] == "/admin/system/health"
    assert not any(f.startswith(("/admin/health", "/admin/settings", "/admin/backup", "/admin/newsroom")) for f in fixes.values())


def test_feature_names_in_audit_view(admin):
    from marsad.audit_view import action_ar

    assert action_ar("feature.enable") == "تشغيل ميزة من «المزايا»"
    assert action_ar("feature.disable") == "إطفاء ميزة من «المزايا»"


def test_background_ticks_skip_disabled_features(admin, monkeypatch):
    from marsad import tasks

    admin.put("/api/admin/features/audio_sources", json={"enabled": False})
    called = []
    monkeypatch.setattr("marsad.reach.audio.tick", lambda db: called.append(1) or {})
    assert tasks.audio_sources_tick(timestamp=0) == {"skipped": "feature_off"}
    assert not called


def test_investigations_off_hides_case_action_in_intake(admin):
    from marsad.api import intake
    from marsad.models import User
    from marsad.db import get_db

    db = next(get_db())
    try:
        u = db.query(User).first()
        assert any(a["id"] == "case" for a in intake._actions(u, ["case", "rumor"]))
        admin.put("/api/admin/features/investigations", json={"enabled": False})
        assert [a["id"] for a in intake._actions(u, ["case", "rumor"])] == ["rumor"]
    finally:
        db.close()


def test_policy_links_point_to_new_admin_pages(admin):
    from marsad.newsroom.policy import RULES

    links = {r[0]: r[2] for r in RULES}
    assert links["four_eyes"] == "/admin/team/approval"
    assert links["public_pages"] == "/admin/public/pages"
