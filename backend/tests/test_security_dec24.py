"""فحص الأمان (24 ديسمبر، الفريق H1): ملف النقل مشفّر كله، النسخة اليومية مشفّرة، التحقق بخطوتين، حدود الطلبات،
رمز الإعداد على الخادم، ترويسات الأمان، المسارات الخطرة في ملف النقل، والترقية من إصدار أقدم."""

from __future__ import annotations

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
        assert set(head) == {"format", "app", "encrypted", "salt"} and head["encrypted"] is True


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
