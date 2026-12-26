"""فحص الأمان (24 ديسمبر، الفريق H1): ملف النقل مشفّر كله، النسخة اليومية مشفّرة، التحقق بخطوتين، حدود الطلبات،
رمز الإعداد على الخادم، ترويسات الأمان، المسارات الخطرة في ملف النقل، والترقية من إصدار أقدم."""

from __future__ import annotations

import os

import base64
import json
import zipfile

import pytest

from tests.conftest import ADMIN, invite_user

PASS = "عبارة-مرور-طويلة-2026"


# ---------- 1. ملف النقل مشفّر كله ----------

def test_transfer_bundle_is_fully_encrypted(admin, tmp_path):
    from marsad import transfer
    from marsad.db import get_engine

    admin.post("/api/claims", json={"text": "ادّعاء سري جدًا عن أسعار الخبز في الكرك"})
    admin.post("/api/cases", json={"title": "تحقيق في عقود الأفق", "summary": "ملخص"})
    out = tmp_path / "x.marsad"
    transfer.export_bundle(get_engine(), out, PASS)
    raw = out.read_bytes()
    for secret in ("ghayth@example.com", "argon2", "الكرك", "عقود الأفق", "users"):
        assert secret.encode() not in raw, secret
    with zipfile.ZipFile(out) as z:
        names = z.namelist()
        assert not any(n.startswith("tables/") for n in names)
        head = json.loads(z.read("manifest.json"))
        assert set(head) == {"format", "app", "encrypted", "salt", "kdf"} and head["encrypted"] is True


def test_transfer_api_deletes_file_after_download(admin):
    from marsad.core.paths import ensure_storage

    r = admin.post("/api/admin/transfer/export", json={"passphrase": PASS}).json()
    assert r["encrypted"] and "يُحذف من الخادم" in r["note"]
    p = ensure_storage().exports / r["name"]
    assert p.exists()
    d = admin.get(f"/api/admin/transfer/{r['name']}")
    assert d.status_code == 200 and d.content[:2] == b"PK"
    assert not p.exists()
    again = admin.get(f"/api/admin/transfer/{r['name']}")
    assert again.status_code == 404 and "حُذف ملف النقل من الخادم" in again.json()["detail"]


def test_transfer_files_older_than_a_day_are_pruned(admin):
    import os
    import time

    from marsad import transfer
    from marsad.core.paths import ensure_storage

    d = ensure_storage().exports
    old = d / "marsad-20260101-000000.marsad"
    old.write_bytes(b"x")
    os.utime(old, (time.time() - 25 * 3600,) * 2)
    keep = d / "ملف آخر للمستخدم.txt"
    keep.write_text("لا يُمس")
    assert transfer.prune_exports() == 1
    assert not old.exists() and keep.exists()


def test_legacy_plaintext_bundle_still_imports_with_warning(admin, tmp_path, monkeypatch):
    """ملف نقل من الإصدار السابق (الصيغة 1) يُستورد، مع تحذير بأنه غير مشفّر."""
    import os

    from marsad import crypto, transfer
    from marsad.db import get_engine, init_engine, migrate
    from marsad.migrate import current_revision

    eng = get_engine()
    salt = os.urandom(16)
    box = transfer._pass_key(PASS, salt)
    legacy = tmp_path / "old.marsad"
    with eng.connect() as conn, zipfile.ZipFile(legacy, "w") as z:
        from sqlalchemy import select

        for t in transfer._tables():
            rows = conn.execute(select(t)).mappings().all()
            z.writestr(f"tables/{t.name}.jsonl", "\n".join(json.dumps({k: transfer._ser(v) for k, v in r.items()}, ensure_ascii=False) for r in rows))
        z.writestr("files/archive/a.txt", "ملف قديم")
        z.writestr("files/archive/../../evil.txt", "خارج المجلد")
        z.writestr("secret.enc", box.encrypt(crypto.master_secret().encode()))
        z.writestr("manifest.json", json.dumps({"format": 1, "created_at": "2026-11-01T00:00:00+00:00", "revision": current_revision(eng),
                                                "salt": base64.b64encode(salt).decode(), "tables": {}, "files": 2}))
    eng.dispose()
    monkeypatch.setenv("MARSAD_HOME", str(tmp_path / "new"))
    monkeypatch.setenv("MARSAD_DATABASE_URL", f"sqlite:///{tmp_path / 'new.db'}")
    from marsad.config import get_settings

    get_settings.cache_clear()
    e2 = init_engine(f"sqlite:///{tmp_path / 'new.db'}")
    migrate()
    r = transfer.import_bundle(e2, legacy, PASS)
    assert r["format"] == 1 and any("غير مشفّرة" in w for w in r["warnings"])
    assert r["files"] == 1
    assert not (tmp_path / "new" / "evil.txt").exists() and not (tmp_path / "evil.txt").exists()


# ---------- 8. المسارات الخطرة في ملف النقل ----------

@pytest.mark.parametrize("rel,ok", [("a/b.txt", True), ("../x", False), ("/etc/passwd", False), ("C:/Windows/x", False),
                                     ("c:x", False), ("a\\..\\..\\x", False), ("a/../../x", False), ("", False),
                                     ("وثيقة 01 - عقد.pdf", True)])
def test_safe_rel(rel, ok):
    from marsad.transfer import safe_rel

    assert safe_rel(rel) is ok


# ---------- 16. الاسترداد من إصدار أقدم ----------

def test_revision_relation():
    from marsad.migrate import head_revision
    from marsad.transfer import revision_relation

    h = head_revision()
    assert revision_relation(h, h) == "same"
    assert revision_relation("0010", h) == "older"
    assert revision_relation("9999_future", h) == "newer"


def test_import_bundle_from_older_revision_is_upgraded(tmp_path, monkeypatch):
    """ملف من قاعدة بإصدار أقدم: يُحمَّل في قاعدة مؤقتة بإصداره ثم يُرحَّل، بدل رفضه."""
    from alembic import command
    from sqlalchemy import create_engine, insert, MetaData

    from marsad import transfer
    from marsad.migrate import _config

    monkeypatch.setenv("MARSAD_HOME", str(tmp_path / "app"))
    monkeypatch.setenv("MARSAD_DATABASE_URL", f"sqlite:///{tmp_path / 'cur.db'}")
    from marsad.config import get_settings

    get_settings.cache_clear()
    old = create_engine(f"sqlite:///{tmp_path / 'old.db'}")
    with old.begin() as conn:
        command.upgrade(_config(conn), "0020_item_when_index")
    md = MetaData()
    md.reflect(old)
    with old.begin() as conn:
        conn.execute(insert(md.tables["users"]), [{"email": "old@example.com", "full_name": "قديم", "is_active": True,
                                                   "totp_enabled": False, "failed_logins": 0,
                                                   "created_at": __import__("datetime").datetime(2026, 11, 1)}])
        conn.execute(insert(md.tables["roles"]), [{"id": 7, "key": "journalist", "name_ar": "صحفي", "name_en": "", "description": "",
                                                   "builtin": True, "priority": 50}])
    out = tmp_path / "old.marsad"
    transfer.export_bundle(old, out, PASS)  # قبل الترقية: جداول القاعدة كما هي
    old.dispose()
    from marsad.db import init_engine, migrate

    cur = init_engine(f"sqlite:///{tmp_path / 'cur.db'}")
    migrate()
    r = transfer.import_bundle(cur, out, PASS)
    assert any("أقدم" in w for w in r["warnings"])
    from sqlalchemy import text

    with cur.connect() as conn:
        assert conn.execute(text("SELECT email FROM users")).scalar() == "old@example.com"
        # ترحيل 0021 أُجري على البيانات القديمة: الصحفي يملك «حل التمارين»
        assert conn.execute(text("SELECT count(*) FROM role_permissions rp JOIN roles r ON r.id = rp.role_id "
                                 "WHERE r.key = 'journalist' AND rp.permission = 'training.participate'")).scalar() == 1


# ---------- 2. النسخة اليومية مشفّرة في التثبيت الجديد ----------

def test_daily_backup_encrypted_by_default_and_passphrase_reveal(admin):
    rows = admin.get("/api/admin/backup/packages").json()
    daily = next(r for r in rows if r["id"] == "daily")
    assert daily["encrypt"] is True and daily["has_passphrase"] and daily.get("auto_passphrase")
    h = admin.get("/api/admin/backup/health").json()
    assert any(w["kind"] == "auto_passphrase" for w in h["warnings"])
    assert admin.post("/api/admin/backup/packages/daily/passphrase", json={"password": "wrong-password-x"}).status_code == 403
    pp = admin.post("/api/admin/backup/packages/daily/passphrase", json={"password": ADMIN["password"]}).json()["passphrase"]
    assert len(pp) >= 20
    assert not any(w["kind"] == "auto_passphrase" for w in admin.get("/api/admin/backup/health").json()["warnings"])
    admin.post("/api/admin/backup/packages/daily/run")
    t = admin.post("/api/admin/backup/packages/daily/test")
    assert t.status_code == 200 and t.json()["ok"] and t.json()["rows"] > 0
    h = admin.get("/api/admin/backup/health").json()
    d = next(p for p in h["packages"] if p["id"] == "daily")
    assert d["last_test_ok"] and d["encrypt"]


def test_unencrypted_daily_warns_and_switching_encryption_uses_new_folder(admin):
    from marsad.core.paths import ensure_storage

    daily = next(r for r in admin.get("/api/admin/backup/packages").json() if r["id"] == "daily")
    body = {**daily, "encrypt": False, "passphrase": None}
    assert admin.put("/api/admin/backup/packages/daily", json=body).status_code == 200
    admin.post("/api/admin/backup/packages/daily/run")
    w = admin.get("/api/admin/backup/health").json()["warnings"]
    assert any(x["kind"] == "unencrypted" and "من يصل إلى المجلد يقرأ كل البيانات" in x["text"] for x in w)
    # تشغيل التشفير من جديد: لا خطأ «فيه نسخ غير مشفّرة»، بل مجلد جديد، والقديم يبقى
    r = admin.put("/api/admin/backup/packages/daily", json={**body, "encrypt": True, "passphrase": "عبارة يختارها المدير"})
    assert r.status_code == 200, r.text
    assert r.json()["store"].startswith("النسخة اليومية - مشفّرة")
    assert (ensure_storage().backups / "النسخة اليومية").exists()
    run = admin.post("/api/admin/backup/packages/daily/run")
    assert run.status_code == 200
    pk = next(r for r in admin.get("/api/admin/backup/packages").json() if r["id"] == "daily")
    assert pk["last_status"] == "ok", pk


def test_backup_taken_before_pending_migration_and_restorable(tmp_path, monkeypatch):
    from alembic import command
    from sqlalchemy import MetaData, create_engine, insert, text

    from marsad import transfer
    from marsad.migrate import _config

    url = f"sqlite:///{tmp_path / 'd.db'}"
    monkeypatch.setenv("MARSAD_HOME", str(tmp_path / "app"))
    monkeypatch.setenv("MARSAD_DATABASE_URL", url)
    from marsad.config import get_settings

    get_settings.cache_clear()
    eng = create_engine(url)
    with eng.begin() as conn:
        command.upgrade(_config(conn), "0020_item_when_index")
    md = MetaData()
    md.reflect(eng)
    import datetime as dt

    with eng.begin() as conn:
        conn.execute(insert(md.tables["users"]), [{"email": "a@example.com", "full_name": "", "is_active": True, "totp_enabled": False,
                                                   "failed_logins": 0, "created_at": dt.datetime(2026, 11, 1)}])
    eng.dispose()
    from marsad.db import init_engine, migrate

    e = init_engine(url)
    migrate()
    files = transfer.list_backups()
    assert len(files) == 1
    with e.begin() as conn:
        conn.execute(text("DELETE FROM users"))
    transfer.restore_backup(e, files[0])  # نسخة بإصدار أقدم: تُرقّى ثم تُستعاد
    with e.connect() as conn:
        assert conn.execute(text("SELECT email FROM users")).scalar() == "a@example.com"
    migrate()  # لا ترحيل معلّق: لا نسخة جديدة
    assert len(transfer.list_backups()) == 1


# ---------- 3. التحقق بخطوتين لا يُوقف بجلسة وحدها ----------

def _enable_totp(c):
    import pyotp

    uri = c.post("/api/me/totp/start").json()["otpauth_uri"]
    secret = pyotp.parse_uri(uri).secret
    assert c.post("/api/me/totp/confirm", json={"code": pyotp.TOTP(secret).now()}).status_code == 200
    return secret


def test_totp_cannot_be_reset_with_session_only(admin):
    import pyotp

    secret = _enable_totp(admin)
    # جلسة مسروقة وحدها لا تعيد الربط ولا توقفه
    assert admin.post("/api/me/totp/start").status_code == 403
    assert admin.post("/api/me/totp/start", json={"password": ADMIN["password"], "code": "000000"}).status_code == 403
    assert admin.get("/api/me").json()["totp_enabled"] is True
    # إعادة الربط بكلمة المرور والرمز: السر القديم يبقى يعمل حتى يُؤكَّد الجديد
    uri = admin.post("/api/me/totp/start", json={"password": ADMIN["password"], "code": pyotp.TOTP(secret).now()}).json()["otpauth_uri"]
    new = pyotp.parse_uri(uri).secret
    from marsad.db import get_db
    from marsad.models import User

    db = next(get_db())
    from marsad.auth.totp_store import unseal

    assert unseal(db.query(User).first().totp_secret) == secret  # السر في القاعدة مشفّر
    db.close()
    assert admin.post("/api/me/totp/confirm", json={"code": pyotp.TOTP(new).now()}).status_code == 200
    notes = admin.get("/api/me/notifications").json()
    assert any("تطبيق جديد" in (n.get("text") or "") for n in (notes if isinstance(notes, list) else notes.get("items", [])))
    # الإيقاف يحتاج كلمة المرور والرمز، ويُبلَّغ صاحبه
    assert admin.post("/api/me/totp/disable", json={"password": "wrong-pass-123", "code": pyotp.TOTP(new).now()}).status_code == 403
    r = admin.post("/api/me/totp/disable", json={"password": ADMIN["password"], "code": pyotp.TOTP(new).now()})
    assert r.status_code == 200 and r.json()["totp_enabled"] is False
    log = admin.get("/api/me/security-log").json()
    assert {"totp.enabled", "totp.rebound", "totp.disabled"} <= {x["action"] for x in log}


def test_required_2fa_policy_blocks_disable(admin):
    import pyotp

    secret = _enable_totp(admin)
    r = admin.put("/api/admin/settings/security", json={"roles": ["admin", "nonexistent"]})
    assert r.status_code == 200 and r.json()["require_2fa_roles"] == ["admin"]
    assert admin.get("/api/me").json()["totp_required"] is True
    r = admin.post("/api/me/totp/disable", json={"password": ADMIN["password"], "code": pyotp.TOTP(secret).now()})
    assert r.status_code == 403 and "إلزامي" in r.json()["detail"]


# ---------- 5. حدود الحقول والطلبات ----------

def test_login_rejects_huge_fields(make_client, admin):
    c = make_client()
    r = c.post("/api/auth/login", json={"email": "a" * 300 + "@x.com", "password": "x"})
    assert r.status_code == 422
    r = c.post("/api/auth/login", json={"email": "a@x.com", "password": "p" * 2000})
    assert r.status_code == 422
    big = '{"email": "' + "a" * (3 * 1024 * 1024) + '", "password": "x"}'
    r = c.post("/api/auth/login", content=big, headers={"Content-Type": "application/json"})
    assert r.status_code == 413 and "2 ميغابايت" in r.json()["detail"]


def test_audit_target_truncated():
    from marsad.audit import record

    class FakeDb:
        def add(self, row):
            self.row = row

    d = FakeDb()
    record(d, None, "login.failed", "email", "x" * 5000, ip="1" * 300)
    assert len(d.row.target_id) == 64 and len(d.row.ip) == 64


def test_throttle_prunes_and_caps():
    from marsad.auth import throttle

    throttle.reset()
    old = 1_000_000.0
    for i in range(50):
        throttle.failed(f"u{i}@x.com", "9.9.9.9", 5, 15, now=old)
    assert len(throttle._KEY) == 50
    throttle.failed("later@x.com", "8.8.8.8", 5, 15, now=old + 3600)
    assert len(throttle._KEY) == 1 and ("later@x.com", "8.8.8.8") in throttle._KEY
    throttle.failed("y" * 10000, "7.7.7.7", 5, 15, now=old + 3601)
    assert all(len(k[0]) <= 255 for k in throttle._KEY)
    throttle.reset()


# ---------- 10. إبطاء الحساب من أجهزة كثيرة، دون قفل صاحبه ----------

def test_account_slowdown_across_ips_spares_known_device():
    from marsad.auth import throttle

    throttle.reset()
    t = 2_000_000.0
    throttle.succeeded("boss@x.com", "10.0.0.1", now=t)  # جهاز صاحب الحساب
    for i in range(throttle.ACCT_LIMIT + 1):
        throttle.failed("boss@x.com", f"6.6.6.{i}", 100, 15, now=t + i)
    with pytest.raises(throttle.Throttled, match="أجهزة مختلفة"):
        throttle.check("boss@x.com", "6.6.6.250", 100, 15, now=t + 12)
    throttle.check("boss@x.com", "10.0.0.1", 100, 15, now=t + 12)  # صاحبه يدخل
    throttle.check("boss@x.com", "6.6.6.250", 100, 15, now=t + 12 + throttle.ACCT_MAX_WAIT)  # إبطاء لا قفل
    throttle.reset()


def test_owner_notified_of_lockout(admin, make_client):
    from marsad.auth import throttle

    c = make_client()
    for _ in range(5):
        c.post("/api/auth/login", json={"email": ADMIN["email"], "password": "wrong-password"})
    throttle.reset()
    notes = admin.get("/api/me/notifications").json()
    items = notes if isinstance(notes, list) else notes.get("items", [])
    assert any("محاولات دخول خاطئة كثيرة على حسابك" in (n.get("text") or "") for n in items)


# ---------- 6. رمز الإعداد على الخادم ----------

def test_server_setup_requires_code(make_client, monkeypatch, tmp_path):
    monkeypatch.setenv("MARSAD_MODE", "server")
    monkeypatch.setenv("MARSAD_SETUP_CODE", "ABCD-1234-EF56-7890")
    from marsad.config import get_settings

    get_settings.cache_clear()
    c = make_client()
    st = c.get("/api/setup").json()
    assert st["setup_code_required"] is True
    r = c.post("/api/setup", json=ADMIN)
    assert r.status_code == 403 and "رمز الإعداد" in r.json()["detail"]
    r = c.post("/api/setup", json={**ADMIN, "setup_code": "abcd1234ef567890"})
    assert r.status_code == 200, r.text


def test_generated_setup_code_file(monkeypatch, app_env):
    monkeypatch.setenv("MARSAD_MODE", "server")
    monkeypatch.delenv("MARSAD_SETUP_CODE", raising=False)
    from marsad.auth import setup_code
    from marsad.config import get_settings

    get_settings.cache_clear()
    code = setup_code.current()
    assert code and setup_code.check(code, "1.2.3.4") is None
    assert setup_code.check("wrong", "1.2.3.4")
    setup_code.consume()
    assert setup_code.current(create=False) is None


def test_desktop_setup_only_from_this_machine(monkeypatch, app_env):
    from marsad.auth import setup_code

    assert setup_code.check("", "127.0.0.1") is None
    assert "الجهاز نفسه" in setup_code.check("", "192.168.1.5")


# ---------- 9. الجهاز لا يصدّق X-Forwarded-For ----------

def test_desktop_serve_disables_proxy_headers(monkeypatch):
    import uvicorn

    from marsad import desktop

    seen = {}
    # «serve» يضبط متغيرات بيئة الجهاز بـ setdefault: تُضبط هنا لتُستعاد بعد الاختبار، وإلا شغّل كل تطبيق بعده
    # عاملًا مضمّنًا يكتب في القاعدة مع الاختبارات («database is locked» متقطّع)
    monkeypatch.setenv("MARSAD_EMBEDDED_WORKER", "0")
    monkeypatch.setenv("MARSAD_MODE", os.environ.get("MARSAD_MODE", "server"))
    from marsad.ops import startup
    monkeypatch.setattr(startup, "phase", lambda *a, **k: None)
    monkeypatch.setattr(uvicorn, "run", lambda app, **kw: seen.update(kw))
    desktop.main(["serve", "--port", "8123"])
    assert seen["proxy_headers"] is False and seen["forwarded_allow_ips"] == ""


# ---------- 11-14. الترويسات، التوثيق، المضيف ----------

def test_security_headers_and_docs_closed(admin):
    r = admin.get("/api/setup")
    assert r.headers["x-frame-options"] == "DENY" and r.headers["x-content-type-options"] == "nosniff"
    assert "referrer-policy" in r.headers and "permissions-policy" in r.headers
    assert admin.get("/api/docs").status_code == 404
    assert admin.get("/api/openapi.json").status_code == 404


def test_spa_page_has_csp(make_client, tmp_path, app_env):
    from marsad.main import create_app
    from tests.conftest import Client

    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<html><body>مرصد التحقق</body></html>", encoding="utf-8")
    with Client(create_app(dist)) as c:
        r = c.get("/claims")
        csp = r.headers["content-security-policy"]
        assert "script-src 'self'" in csp and "frame-ancestors 'none'" in csp and "object-src 'none'" in csp


def test_host_allowlist_blocks_rebinding(admin):
    assert admin.get("/api/setup", headers={"Host": "evil.example"}).status_code == 421
    assert admin.get("/api/setup", headers={"Host": "127.0.0.1:8080"}).status_code == 200
    assert admin.get("/api/setup", headers={"Host": "localhost"}).status_code == 200


def test_server_host_allowlist_uses_domain(monkeypatch, app_env):
    from marsad.config import get_settings
    from marsad.core.security_mw import allowed_hosts

    monkeypatch.setenv("MARSAD_MODE", "server")
    get_settings.cache_clear()
    monkeypatch.delenv("MARSAD_DOMAIN", raising=False)
    assert allowed_hosts() is None
    monkeypatch.setenv("MARSAD_DOMAIN", "marsad.example.org")
    assert "marsad.example.org" in allowed_hosts()


def test_foi_attachment_is_download_only(admin):
    r = admin.post("/api/foi", json={"authority": "وزارة", "subject": "طلب", "submitted_at": "2026-12-01"})
    if r.status_code != 200:
        pytest.skip(r.text)
    rid = r.json()["id"]
    up = admin.post(f"/api/foi/{rid}/attachments", files={"file": ("x.html", b"<script>alert(1)</script>", "text/html")})
    if up.status_code != 200:
        pytest.skip(up.text)
    d = admin.get(f"/api/foi/{rid}/attachments/0")
    assert d.headers["content-type"].startswith("application/octet-stream")
    assert "default-src 'none'" in d.headers["content-security-policy"] and d.headers["x-content-type-options"] == "nosniff"


# ---------- 21. الجلسات والأجهزة ----------

def test_sessions_page_list_and_end(admin, make_client):
    other = make_client()
    r = other.post("/api/auth/login", json={"email": ADMIN["email"], "password": ADMIN["password"]},
                   headers={"User-Agent": "Mozilla/5.0 (Linux; Android 14) Chrome/120"})
    assert r.status_code == 200
    rows = admin.get("/api/me/sessions").json()
    assert len(rows) == 2 and sum(1 for x in rows if x["current"]) == 1
    assert any(x["device"] == "Chrome على Android" for x in rows)
    notes = admin.get("/api/me/notifications").json()
    items = notes if isinstance(notes, list) else notes.get("items", [])
    assert any("جهاز جديد" in (n.get("text") or "") for n in items)
    sid = next(x["id"] for x in rows if not x["current"])
    assert admin.delete(f"/api/me/sessions/{sid}").status_code == 200
    assert other.get("/api/me").status_code == 401
    assert admin.post("/api/me/sessions/end-others").json()["ended"] == 0
    assert any(x["action"] == "session.ended" for x in admin.get("/api/me/security-log").json())


# ---------- 22. تشفير دفتر المصادر لكل مستخدم ----------

def _db():
    from marsad.db import get_db

    return next(get_db())


def test_contacts_encrypted_per_user_admin_cannot_read(admin, make_client):
    from marsad import crypto
    from marsad.models.desk import Contact, ContactKey

    j, jid = invite_user(admin, make_client, "j@example.com", ["journalist"])
    st = j.get("/api/me/vault").json()
    assert st["state"] == "ready" and st["has_recovery_code"] is False and "المدير" in st["visibility"]["private"]
    cid = j.post("/api/contacts", json={"name": "مصدر الوزارة", "methods": [{"kind": "phone", "value": "+962790000000"}]}).json()["id"]
    db = _db()
    c = db.get(Contact, cid)
    assert c.data_enc.startswith("u1:")
    with pytest.raises(ValueError):
        crypto.decrypt(c.data_enc[3:])  # سر البرنامج لا يفتحه
    assert db.query(ContactKey).filter_by(contact_id=cid).count() == 1
    db.close()
    assert j.get(f"/api/contacts/{cid}").json()["name"] == "مصدر الوزارة"
    j.post(f"/api/contacts/{cid}/log", json={"method": "call", "note": "قال إن القرار سيصدر الخميس"})
    assert j.get(f"/api/contacts/{cid}").json()["log"][0]["note"] == "قال إن القرار سيصدر الخميس"
    # المدير لا يرى الدفتر (لا صلاحية، ولا مفتاح)
    assert admin.get(f"/api/contacts/{cid}").status_code == 404


def test_legacy_contacts_migrate_on_login_without_loss(admin, make_client):
    """مصادر مشفّرة بسر البرنامج (قبل الترقية) لصاحب بلا مفتاح بعد: تُقرأ كما هي، ثم تُنقل عند دخوله."""
    import json as _json

    from marsad import crypto
    from marsad.models import User
    from marsad.models.desk import Contact, ContactLog

    j, jid = invite_user(admin, make_client, "old@example.com", ["journalist"])
    db = _db()
    u = db.get(User, jid)
    u.contacts_pub = u.contacts_priv_pw = None  # كأنه لم يدخل منذ الترقية
    c = Contact(owner_id=jid, data_enc=crypto.encrypt(_json.dumps({"name": "مصدر قديم", "title": "", "org": "", "field": "",
                                                                   "methods": [], "reliability": 4, "reliability_reason": "",
                                                                   "notes": "ملاحظة قديمة"}, ensure_ascii=False)))
    db.add(c)
    db.flush()
    db.add(ContactLog(contact_id=c.id, user_id=jid, method="call", note_enc=crypto.encrypt(_json.dumps("تواصل قديم", ensure_ascii=False))))
    db.commit()
    cid = c.id
    db.close()
    # جلسته القديمة بلا مفتاح: المصدر القديم يبقى مقروءًا
    assert j.get(f"/api/contacts/{cid}").json()["name"] == "مصدر قديم"
    assert j.get("/api/me/vault").json()["state"] == "new"
    j2 = make_client()
    assert j2.post("/api/auth/login", json={"email": "old@example.com", "password": "user-password-1"}).status_code == 200
    db = _db()
    c = db.get(Contact, cid)
    assert c.data_enc.startswith("u1:")
    assert db.query(ContactLog).filter_by(contact_id=cid).first().note_enc.startswith("u1:")
    db.close()
    got = j2.get(f"/api/contacts/{cid}").json()
    assert got["name"] == "مصدر قديم" and got["notes"] == "ملاحظة قديمة" and got["log"][0]["note"] == "تواصل قديم"
    # الجلسة القديمة (قبل الترقية) ترى المصدر مقفلًا وتفتحه بكلمة المرور
    lst = j.get("/api/contacts").json()
    assert lst["locked"] == 1
    assert j.post("/api/me/vault/unlock", json={"password": "wrong-password-0"}).status_code == 403
    assert j.post("/api/me/vault/unlock", json={"password": "user-password-1"}).json()["state"] == "ready"
    assert j.get(f"/api/contacts/{cid}").json()["name"] == "مصدر قديم"


def test_shared_contact_key_granted_and_revoked(admin, make_client):
    from marsad.models.desk import ContactKey

    a, aid = invite_user(admin, make_client, "a@example.com", ["journalist"])
    b, bid = invite_user(admin, make_client, "b@example.com", ["journalist"])
    cid = a.post("/api/contacts", json={"name": "مصدر مشترك"}).json()["id"]
    assert a.put(f"/api/contacts/{cid}/share", json={"user_ids": [bid]}).status_code == 200
    assert b.get(f"/api/contacts/{cid}").json()["name"] == "مصدر مشترك"
    b.post(f"/api/contacts/{cid}/log", json={"method": "meeting", "note": "لقاء الزميل"})
    assert a.get(f"/api/contacts/{cid}").json()["log"][0]["note"] == "لقاء الزميل"
    a.put(f"/api/contacts/{cid}/share", json={"user_ids": []})
    db = _db()
    assert db.query(ContactKey).filter_by(contact_id=cid, user_id=bid).count() == 0
    db.close()
    assert b.get(f"/api/contacts/{cid}").status_code == 404


def test_password_reset_then_recovery_code(admin, make_client):
    j, jid = invite_user(admin, make_client, "r@example.com", ["journalist"])
    cid = j.post("/api/contacts", json={"name": "مصدر حساس"}).json()["id"]
    code = j.post("/api/me/vault/recovery-code").json()["code"]
    assert len(code.replace("-", "")) == 24 and j.get("/api/me/vault").json()["has_recovery_code"]
    tok = admin.post(f"/api/admin/users/{jid}/password-reset").json()["invite_token"]
    c = make_client()
    assert c.post("/api/invite/accept", json={"token": tok, "password": "brand-new-pass-9"}).status_code == 200
    assert c.get("/api/me/vault").json()["state"] == "locked"
    assert c.get(f"/api/contacts/{cid}").json()["locked"] is True
    assert c.post("/api/me/vault/unlock", json={"password": "brand-new-pass-9"}).status_code == 409
    assert c.post("/api/me/vault/recover", json={"code": "AAAA-BBBB-CCCC-DDDD-EEEE-FFFF", "password": "brand-new-pass-9"}).status_code == 403
    r = c.post("/api/me/vault/recover", json={"code": code.lower().replace("-", " "), "password": "brand-new-pass-9"})
    assert r.status_code == 200 and r.json()["state"] == "ready"
    assert c.get(f"/api/contacts/{cid}").json()["name"] == "مصدر حساس"
    # الدخول التالي بكلمة المرور الجديدة يفتحه مباشرة
    c2 = make_client()
    c2.post("/api/auth/login", json={"email": "r@example.com", "password": "brand-new-pass-9"})
    assert c2.get(f"/api/contacts/{cid}").json()["name"] == "مصدر حساس"


def test_password_change_keeps_vault(admin, make_client):
    j, jid = invite_user(admin, make_client, "p@example.com", ["journalist"])
    cid = j.post("/api/contacts", json={"name": "مصدر"}).json()["id"]
    assert j.post("/api/me/password", json={"old": "user-password-1", "new": "another-pass-77"}).status_code == 200
    c = make_client()
    c.post("/api/auth/login", json={"email": "p@example.com", "password": "another-pass-77"})
    assert c.get(f"/api/contacts/{cid}").json()["name"] == "مصدر"


def test_start_over_keeps_old_contacts_locked(admin, make_client):
    from marsad.models.desk import Contact

    j, jid = invite_user(admin, make_client, "s@example.com", ["journalist"])
    cid = j.post("/api/contacts", json={"name": "قديم"}).json()["id"]
    code = j.post("/api/me/vault/recovery-code").json()["code"]
    tok = admin.post(f"/api/admin/users/{jid}/password-reset").json()["invite_token"]
    c = make_client()
    c.post("/api/invite/accept", json={"token": tok, "password": "brand-new-pass-9"})
    assert c.post("/api/me/vault/start-over", json={"password": "brand-new-pass-9", "confirm": "نعم"}).status_code == 422
    r = c.post("/api/me/vault/start-over", json={"password": "brand-new-pass-9", "confirm": "دفتر جديد"})
    assert r.status_code == 200 and r.json()["locked_contacts"] == 1
    db = _db()
    assert db.get(Contact, cid) is not None  # لم يُحذف
    db.close()
    new = c.post("/api/contacts", json={"name": "جديد"}).json()["id"]
    assert c.get(f"/api/contacts/{new}").json()["name"] == "جديد"
    assert c.get(f"/api/contacts/{cid}").json()["locked"] is True
    # وُجد الرمز القديم: يفتح المصادر المقفلة
    assert c.post("/api/me/vault/recover-old", json={"code": code}).json()["reopened"] == 1
    assert c.get(f"/api/contacts/{cid}").json()["name"] == "قديم"


def test_transfer_keeps_private_contacts_readable_by_owner(admin, make_client, tmp_path, monkeypatch):
    """ملف النقل لا يعيد تشفير الدفتر الخاص (مفتاحه عند صاحبه): يفتحه صاحبه على الخادم الجديد بكلمة مروره."""
    from marsad import transfer
    from marsad.db import get_engine, init_engine, migrate

    j, jid = invite_user(admin, make_client, "t@example.com", ["journalist"])
    cid = j.post("/api/contacts", json={"name": "مصدر منقول"}).json()["id"]
    out = tmp_path / "t.marsad"
    transfer.export_bundle(get_engine(), out, PASS)
    get_engine().dispose()
    monkeypatch.setenv("MARSAD_HOME", str(tmp_path / "srv"))
    monkeypatch.setenv("MARSAD_DATABASE_URL", f"sqlite:///{tmp_path / 'srv.db'}")
    monkeypatch.setenv("MARSAD_SECRET_KEY", "another-server-secret")
    from marsad.config import get_settings

    get_settings.cache_clear()
    e = init_engine(f"sqlite:///{tmp_path / 'srv.db'}")
    migrate()
    transfer.import_bundle(e, out, PASS)
    from marsad.main import create_app
    from tests.conftest import Client

    with Client(create_app()) as c:
        assert c.post("/api/auth/login", json={"email": "t@example.com", "password": "user-password-1"}).status_code == 200
        assert c.get(f"/api/contacts/{cid}").json()["name"] == "مصدر منقول"


# ---------- 23. الواجهة العامة لا تُخرج ادّعاءات التحقيقات والسرية ----------

def test_v1_claims_excludes_case_linked_and_confidential(admin):
    from marsad.models.claims import Claim, Evidence

    a = admin.post("/api/claims", json={"text": "ادّعاء عام عن أسعار الوقود في عمّان"}).json()["id"]
    b = admin.post("/api/claims", json={"text": "ادّعاء مرتبط بتحقيق في عقود البلدية"}).json()["id"]
    c = admin.post("/api/claims", json={"text": "ادّعاء يذكر مواطنًا عاديًا باسمه الكامل"}).json()["id"]
    db = _db()
    db.add(Evidence(claim_id=b, case_id=1, kind="link", title="من التحقيق", url="https://example.org/x"))
    cl = db.get(Claim, c)
    cl.meta = {**(cl.meta or {}), "private_people": True}
    db.commit()
    db.close()
    # «claims.read.open»: يرى ما قيد التحقق أيضًا (دونه يرى ما أرسله وما اعتُمد فقط، K2)؛ المحجوب يبقى محجوبًا
    tok = admin.post("/api/api-access/tokens", json={"name": "شريك", "scopes": ["claims.read", "claims.read.open"]}).json()["token"]
    H = {"Authorization": f"Bearer {tok}"}
    ids = [x["id"] for x in admin.get("/api/v1/claims", headers=H).json()["claims"]]
    assert a in ids and b not in ids and c not in ids
    assert admin.get(f"/api/v1/claims/{b}", headers=H).status_code == 404
    assert admin.get(f"/api/v1/claims/{a}", headers=H).status_code == 200


# ---------- 20. بيانات التحقيقات لا تُرسل إلى خدمات سحابية ----------

def test_case_evidence_translation_stays_local(admin):
    from marsad.models.claims import Evidence
    from tests.test_engines import add_engine

    cloud = add_engine(admin, "سحابي", output={"translation": "ترجمة سحابية", "source_lang": "en"}, local=False, price=(0.1, 0.2))
    admin.put("/api/engines/settings/current", json={"default_engine_id": cloud})
    cid = admin.post("/api/claims", json={"text": "إغلاق محطات الوقود في عمان اليوم"}).json()["id"]
    admin.post(f"/api/claims/{cid}/evidence", json={"kind": "note", "title": "Leaked memo", "note": "The minister signed the contract."})
    eid = admin.get(f"/api/claims/{cid}").json()["evidence"][0]["id"]
    db = _db()
    db.get(Evidence, eid).case_id = 5
    db.commit()
    db.close()
    assert admin.get("/api/admin/settings/privacy").json()["block_cloud_case_data"] is True
    r = admin.post(f"/api/translate/evidence/{eid}", json={})
    assert r.status_code == 422 and "محليًا" in r.json()["detail"]
    # محرك محلي موجود: يُستعمل هو بدل السحابي
    add_engine(admin, "محلي", output={"translation": "ترجمة محلية", "source_lang": "en"})
    admin.post(f"/api/translate/evidence/{eid}", json={})
    assert admin.get(f"/api/translate/evidence/{eid}").json()["translation"]["translated"] == "ترجمة محلية"
    # المدير يسمح: الإرسال السحابي يحتاج سببًا يُسجَّل
    admin.put("/api/admin/settings/privacy", json={"block_cloud_case_data": False})
    r = admin.post(f"/api/translate/evidence/{eid}", json={})
    assert r.status_code == 409 and r.json()["needs_reason"] is True
    r = admin.post(f"/api/translate/evidence/{eid}", json={"cloud_reason": "النموذج المحلي لا يعرف هذه اللغة"})
    # ثم قاعدة «اسمح / اسأل / امنع» (26 ديسمبر): مادة التحقيق إلى خدمة سحابية = «اسأل»، والصحفي يوافق مرة واحدة
    assert r.status_code == 409 and r.json()["permission_request"]["action"] == "send_cloud", r.text
    req = r.json()["permission_request"]
    assert admin.post("/api/assistant/permissions/answer", json={"action": "send_cloud", "resource": req["resource"], "reply": "once",
                                                                  "context": req.get("context") or {}}).status_code == 200
    r = admin.post(f"/api/translate/evidence/{eid}", json={"cloud_reason": "النموذج المحلي لا يعرف هذه اللغة"})
    assert r.status_code == 200, r.text
    log = admin.get("/api/admin/audit?action=engines.cloud_personal").json()
    rows = log if isinstance(log, list) else log.get("rows", log.get("items", []))
    assert rows, log


def test_system_health_page(admin):
    from marsad.core import security_mw

    with security_mw._TIMES_LOCK:  # أبطأ 10 مسارات تُجمع لكل العملية: اختبارات سابقة أبطأ قد تملأها
        security_mw._TIMES.clear()
    admin.get("/api/claims")
    h = admin.get("/api/admin/system-health").json()
    assert h["db_bytes"] and h["disks"][0]["free"] and any(r["route"].startswith("GET /api/") for r in h["slowest"])
    assert not any(ch.isdigit() for r in h["slowest"] for ch in r["route"].split(" ", 1)[1] if "{" not in r["route"])  # مسارات عامة لا أرقام
