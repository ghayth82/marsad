"""الموثوقية والحجم والأمن (فريق J3، 24 ديسمبر مساءً): النسخ المتدفقة والمتسقة، أسماء الملفات في النسخ المشفّرة،
حالات «تعمل» التي انقطعت، رمز التحقق لمرة واحدة، العامل بطوابيره، وما يتصل بها."""

from __future__ import annotations

import json
import zipfile
from datetime import datetime, timedelta, timezone

import pytest

from tests.conftest import ADMIN


# ---------- I3: سر التحقق بخطوتين مشفّر، والرمز لمرة واحدة ----------

@pytest.mark.real_totp_clock
def test_totp_secret_encrypted_and_code_single_use(admin, make_client):
    import time

    import pyotp

    from marsad.db import get_db
    from marsad.models import User

    uri = admin.post("/api/me/totp/start").json()["otpauth_uri"]
    secret = pyotp.parse_uri(uri).secret
    t = pyotp.TOTP(secret)
    now = time.time()
    assert admin.post("/api/me/totp/confirm", json={"code": t.at(now)}).status_code == 200
    db = next(get_db())
    u = db.query(User).filter(User.email == ADMIN["email"]).one()
    assert u.totp_secret != secret and secret not in (u.totp_secret or "") and u.totp_secret.startswith("gAAAA")
    db.close()
    login = {"email": ADMIN["email"], "password": ADMIN["password"]}
    # رمز التأكيد نفسه لا يصلح للدخول بعده
    assert make_client().post("/api/auth/login", json={**login, "totp": t.at(now)}).status_code == 401
    nxt = t.at(now + 30)  # الخطوة التالية ضمن النافذة
    assert make_client().post("/api/auth/login", json={**login, "totp": nxt}).status_code == 200
    # الرمز نفسه مرة ثانية: مرفوض (من رآه على كتف صاحبه لا يدخل به)
    r = make_client().post("/api/auth/login", json={**login, "totp": nxt})
    assert r.status_code == 401 and "غير صحيح" in r.json()["detail"]


def test_legacy_plain_totp_secret_still_works_and_gets_sealed(admin, make_client):
    import pyotp

    from marsad.auth.totp_store import is_sealed
    from marsad.db import get_db
    from marsad.models import User

    secret = pyotp.random_base32()
    db = next(get_db())
    u = db.query(User).filter(User.email == ADMIN["email"]).one()
    u.totp_secret, u.totp_enabled = secret, True  # تثبيت قديم: السر نصًا
    db.commit()
    db.close()
    r = make_client().post("/api/auth/login", json={"email": ADMIN["email"], "password": ADMIN["password"],
                                                    "totp": pyotp.TOTP(secret).now()})
    assert r.status_code == 200
    db = next(get_db())
    assert is_sealed(db.query(User).filter(User.email == ADMIN["email"]).one().totp_secret)
    db.close()


def test_transfer_rekeys_sealed_totp_secret(admin, tmp_path):
    """ملف النقل يعيد تشفير سر الخطوتين بسر الجهاز الجديد (كبقية الأسرار)."""
    from marsad.transfer import ENCRYPTED_COLUMNS, _rekey
    from cryptography.fernet import Fernet
    from marsad import crypto

    assert ("users", "totp_secret") in ENCRYPTED_COLUMNS
    f = _rekey(Fernet(crypto.derive("old-secret")), "new-secret")
    assert f("JBSWY3DPEHPK3PXP") == "JBSWY3DPEHPK3PXP"  # سر نصي قديم يمر كما هو
    tok = Fernet(crypto.derive("old-secret")).encrypt(b"JBSWY3DPEHPK3PXP").decode()
    assert Fernet(crypto.derive("new-secret")).decrypt(f(tok).encode()) == b"JBSWY3DPEHPK3PXP"


# ---------- B5/I1/I2: النسخ على قطع، وأسماء الملفات مخفية، ولقطة واحدة ----------

def _claim(admin, text):
    r = admin.post("/api/claims", json={"text": text, "speaker": ""})
    assert r.status_code == 200, r.text
    return r.json()["id"]


def test_backup_tables_written_in_chunks_and_restorable(admin, tmp_path, monkeypatch):
    from marsad import backups, transfer
    from marsad.db import get_engine

    monkeypatch.setattr(transfer, "ROWS_PER_CHUNK", 3)
    monkeypatch.setattr(backups, "row_chunks", lambda conn, t: transfer.row_chunks(conn, t, size=3))
    ids = [_claim(admin, f"ادعاء رقم {i} عن الكهرباء") for i in range(8)]
    store = tmp_path / "s"
    r = backups.create_backup(get_engine(), ["db:claims"], store, "قطع", passphrase="عبارة مرور طويلة")
    with zipfile.ZipFile(r["file"]) as z:
        parts = [n for n in z.namelist() if n.startswith("tables/claims/")]
        h = json.loads(z.read("header.json"))
    assert len(parts) >= 3 and h["format"] == 2 and h["tables"]["claims"] == 8 and h["kdf"] == "s17"
    v = backups.verify(r["file"], "عبارة مرور طويلة")
    assert v["rows"] >= 8
    from marsad.db import get_db
    from marsad.models.claims import Claim

    db = next(get_db())
    for cid in ids[:3]:
        db.delete(db.get(Claim, cid))
    db.commit()
    db.close()
    out = backups.restore(get_engine(), r["file"], ["db:claims"], "merge", "عبارة مرور طويلة", safety=False)
    assert out["tables"]["claims"]["added"] == 3
    db = next(get_db())
    assert all(db.get(Claim, cid) for cid in ids)
    db.close()


def test_encrypted_backup_hides_file_names(admin, tmp_path):
    from marsad import backups
    from marsad.core.paths import ensure_storage
    from marsad.db import get_engine

    d = ensure_storage().foi / "وزارة"
    d.mkdir(parents=True, exist_ok=True)
    (d / "رد - وزارة طلب سري - 1ce6d6a1 - 2026-12-01.txt").write_text("نص الرد السري", encoding="utf-8")
    store = tmp_path / "usb" / "pkg"
    r = backups.create_backup(get_engine(), ["files:foi"], store, "سري", passphrase="عبارة مرور طويلة")
    names = [str(p.relative_to(store)) for p in store.rglob("*")]
    assert not any("وزارة" in n or "طلب سري" in n or "طلبات" in n for n in names), names
    with zipfile.ZipFile(r["file"]) as z:
        assert not any("وزارة" in n for n in z.namelist())
        assert "سري".encode() not in b"".join(z.read(n) for n in z.namelist() if n != "header.json")
    # الاسترداد يعيد الملف باسمه ومكانه
    (d / "رد - وزارة طلب سري - 1ce6d6a1 - 2026-12-01.txt").unlink()
    out = backups.restore(get_engine(), r["file"], ["files:foi"], "merge", "عبارة مرور طويلة", safety=False)
    assert out["files"] == 1 and (d / "رد - وزارة طلب سري - 1ce6d6a1 - 2026-12-01.txt").read_text(encoding="utf-8") == "نص الرد السري"
    # عبارة خاطئة
    with pytest.raises(backups.BackupError, match="غير صحيحة"):
        backups.verify(r["file"], "عبارة أخرى خاطئة")


def test_format1_encrypted_backup_still_restores(admin, tmp_path):
    """نسخة من الإصدار السابق (Fernet، جدول كامل في عنصر واحد، الملفات بأسمائها) تُقرأ وتُسترد."""
    import base64
    import os

    from marsad import backups, crypto
    from marsad.db import get_engine
    from marsad.transfer import _ser
    from sqlalchemy import select

    from marsad.models.claims import Claim

    cid = _claim(admin, "ادعاء في نسخة قديمة")
    store = tmp_path / "old"
    store.mkdir()
    salt = os.urandom(16)
    (store / backups.MARKER).write_text(json.dumps({"format": 1, "salt": base64.b64encode(salt).decode()}), encoding="utf-8")
    box = backups._key("عبارة مرور قديمة", salt)
    tables = backups._tables()
    p = store / f"نسخة - قديمة - 2026-11-01 000000{backups.EXT}"
    from marsad.migrate import current_revision

    with zipfile.ZipFile(p, "w") as z, get_engine().connect() as conn:
        counts = {}
        for g in sorted(backups.db_closure({"claims"})):
            for tn in backups.DB_GROUPS[g]["tables"]:
                if tn in tables:
                    rows = conn.execute(select(tables[tn])).mappings().all()
                    counts[tn] = len(rows)
                    z.writestr(f"tables/{tn}.jsonl", box.encrypt("\n".join(json.dumps({k: _ser(v) for k, v in r.items()},
                                                                                      ensure_ascii=False) for r in rows).encode()))
        z.writestr("files.jsonl", box.encrypt(b""))
        z.writestr("secret.enc", box.encrypt(crypto.master_secret().encode()))
        z.writestr("header.json", json.dumps({"format": 1, "app": "marsad", "created_at": "2026-11-01T00:00:00+00:00",
                                              "package": "قديمة", "revision": current_revision(get_engine()), "encrypted": True,
                                              "secret_id": backups._secret_id(), "items": ["db:claims"],
                                              "auto_added": sorted(f"db:{g}" for g in backups.db_closure({"claims"}) - {"claims"}),
                                              "tables": counts, "files": {}}))
    from marsad.db import get_db

    db = next(get_db())
    db.delete(db.get(Claim, cid))
    db.commit()
    db.close()
    out = backups.restore(get_engine(), str(p), ["db:claims"], "merge", "عبارة مرور قديمة", safety=False)
    assert out["tables"]["claims"]["added"] == 1


def test_snapshot_is_one_transaction(admin):
    """لقطة النسخ معاملة واحدة: ما يُكتب أثناءها لا يظهر في منتصفها."""
    from sqlalchemy import func, select

    from marsad.db import get_engine
    from marsad.models.claims import Claim
    from marsad.transfer import snapshot

    _claim(admin, "ادعاء قبل اللقطة")
    eng = get_engine()
    with snapshot(eng) as conn:
        before = conn.execute(select(func.count()).select_from(Claim)).scalar()
        assert conn.in_transaction()
        _claim(admin, "ادعاء أثناء اللقطة")
        after = conn.execute(select(func.count()).select_from(Claim)).scalar()
    assert before == after


def test_interrupted_export_leaves_no_part_file(admin, tmp_path, monkeypatch):
    from marsad import transfer
    from marsad.db import get_engine

    def boom(*a, **k):
        raise RuntimeError("قرص ممتلئ")

    monkeypatch.setattr(transfer, "_deflate", boom)
    out = tmp_path / "x.marsad"
    with pytest.raises(RuntimeError):
        transfer.export_bundle(get_engine(), out, "عبارة مرور طويلة", include_files=False)
    assert not out.exists() and not list(tmp_path.glob("*.part"))


# ---------- B6: «تعمل» إلى الأبد بعد انقطاع ----------

def test_stale_running_backup_recovered_and_part_files_removed(admin):
    import os
    import time

    from marsad import backups
    from marsad.core.paths import ensure_storage
    from marsad.db import get_db

    db = next(get_db())
    old = (datetime.now(timezone.utc) - timedelta(minutes=10)).isoformat()
    backups._set_status(db, "daily", last_status="running", last_started_at=old, last_beat_at=old)
    d = backups.pkg_dir(next(p for p in backups.packages(db) if p["id"] == "daily"))
    d.mkdir(parents=True, exist_ok=True)
    part = d / f"نسخة - النسخة اليومية - 2026-12-24 030000{backups.EXT}.part"
    part.write_bytes(b"x")
    os.utime(part, (time.time() - 7200, time.time() - 7200))
    db.close()
    # التشغيل اليدوي لا يُرفض بـ 409 لباقة توقفت نبضتها
    r = admin.post("/api/admin/backup/packages/daily/run")
    assert r.status_code == 200, r.text
    db = next(get_db())
    backups._set_status(db, "daily", last_status="running", last_started_at=old, last_beat_at=old)
    assert backups.recover_stale(db) == ["daily"]
    p = next(p for p in backups.packages(db) if p["id"] == "daily")
    assert p["last_status"] == "error" and "انقطع التشغيل" in p["last_message"]
    assert not part.exists()
    # باقة تعمل فعلًا (نبضة حديثة) تبقى
    now = datetime.now(timezone.utc).isoformat()
    backups._set_status(db, "daily", last_status="running", last_started_at=now, last_beat_at=now)
    assert backups.recover_stale(db) == []
    assert admin.post("/api/admin/backup/packages/daily/run").status_code == 409
    db.close()
    assert ensure_storage()


def test_jobs_interrupted_marked_and_old_rows_pruned(admin):
    from marsad.core import jobs
    from marsad.db import get_db
    from marsad.models import SystemSetting

    db = next(get_db())
    old = (datetime.now(timezone.utc) - timedelta(hours=30)).isoformat(timespec="seconds")
    mid = (datetime.now(timezone.utc) - timedelta(minutes=10)).isoformat(timespec="seconds")
    db.add(SystemSetting(key="job.aaaa", value={"id": "aaaa", "status": "running", "boot": "other", "started_at": mid, "beat_at": mid}))
    db.add(SystemSetting(key="job.bbbb", value={"id": "bbbb", "status": "done", "started_at": old, "finished_at": old}))
    db.add(SystemSetting(key="job.cccc", value={"id": "cccc", "status": "running", "boot": "other",
                                                "started_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                                                "beat_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}))
    db.commit()
    r = jobs.recover(db)
    assert r == {"stopped": 1, "pruned": 1}
    assert db.get(SystemSetting, "job.aaaa").value["status"] == "error"
    assert db.get(SystemSetting, "job.bbbb") is None
    assert db.get(SystemSetting, "job.cccc").value["status"] == "running"  # مهمة حية في عملية أخرى
    db.close()
    assert jobs.status("aaaa")["error"] == jobs.STOPPED


# ---------- B9 / B14: العامل بطوابيره ----------

def test_worker_pools_separate_heavy_from_fast():
    from marsad.tasks import bp
    from marsad.worker import pools

    q = {t.name: t.queue for t in bp.tasks.values()}
    assert q["system.heartbeat"] == "fast" and q["alerts.tick"] == "fast"
    assert q["storage.backup_packages"] == "system" and q["ratings.snapshot"] == "system"
    assert q["monitor.check_source"] == "monitor"
    pg = {p["name"]: p for p in pools(sqlite=False)}
    assert pg["monitor"]["concurrency"] > 1 and pg["fast"]["queues"] == ["fast"]
    assert {p["name"]: p for p in pools(sqlite=True)}["monitor"]["concurrency"] == 1


def test_sqlite_source_checks_serialised(app_env, monkeypatch):
    """فحصان معًا على SQLite لا يعملان في اللحظة نفسها (لا «database is locked»)."""
    import threading
    import time

    from marsad.db import get_db, init_engine, migrate
    from marsad.monitor import service

    if not init_engine().dialect.name == "sqlite":
        pytest.skip("القفل لـ SQLite وحده؛ PostgreSQL يفحص عدة مصادر معًا")
    migrate()
    live = {"n": 0, "max": 0}

    def fake(db, src, fetch_full=True, commit_every=0):
        live["n"] += 1
        live["max"] = max(live["max"], live["n"])
        time.sleep(0.05)
        live["n"] -= 1
        return {}

    monkeypatch.setattr(service, "_check_source", fake)

    def go():
        db = next(get_db())
        try:
            service.check_source(db, None)
        finally:
            db.close()

    ts = [threading.Thread(target=go) for _ in range(4)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    assert live["max"] == 1


# ---------- N4: فحص ما قبل التحديث ----------

def test_preflight_blocks_update_with_clear_message(app_env):
    from marsad import transfer
    from marsad.core.paths import ensure_storage
    from marsad.db import get_engine, init_engine, migrate

    init_engine()
    migrate()
    with pytest.raises(transfer.PreflightError) as e:
        transfer.preflight(get_engine(), free=10 * 1024 * 1024, ram=100 * 1024 * 1024)
    assert "انسخ إلى قرص خارجي أولًا" in str(e.value) and "الذاكرة المتاحة" in str(e.value)
    blocked = ensure_storage().logs / transfer.BLOCKED_FILE
    assert blocked.exists()
    assert transfer.preflight(get_engine(), free=50 * 1024**3, ram=8 * 1024**3)["need"] > 0
    assert not blocked.exists()


# ---------- I4: إنهاء الجلسة بعد عدم النشاط ----------

def test_idle_session_expires_and_activity_keeps_it(admin):
    from marsad.auth import service as auth
    from marsad.db import get_db
    from marsad.models import SessionToken

    r = admin.get("/api/admin/settings/session").json()
    assert r["minutes"] == 60 and r["privileged_minutes"] == 30 and "admin" in r["privileged_roles"]
    assert admin.put("/api/admin/settings/session", json={"minutes": 3, "privileged_minutes": 0, "privileged_roles": []}).status_code == 422
    r = admin.put("/api/admin/settings/session", json={"minutes": 60, "privileged_minutes": 20, "privileged_roles": ["admin", "nope"]}).json()
    assert r["privileged_roles"] == ["admin"]
    assert admin.post("/api/auth/active").json()["idle_minutes"] == 20

    def age(minutes):
        db = next(get_db())
        for st in db.query(SessionToken):
            st.last_seen_at = auth.utcnow() - timedelta(minutes=minutes)
        db.commit()
        db.close()

    age(10)
    assert admin.get("/api/admin/users").status_code == 200  # عشر دقائق: ما زالت حيّة
    age(25)
    r = admin.get("/api/admin/users")
    assert r.status_code == 401 and "عدم النشاط" in r.json()["detail"]
    assert admin.get("/api/me").status_code == 401  # حُذفت الجلسة


def test_idle_zero_disables_and_background_polls_do_not_refresh(admin):
    from marsad.auth import service as auth
    from marsad.db import get_db
    from marsad.models import SessionToken

    admin.put("/api/admin/settings/session", json={"minutes": 0, "privileged_minutes": 0, "privileged_roles": []})
    db = next(get_db())
    for st in db.query(SessionToken):
        st.last_seen_at = auth.utcnow() - timedelta(hours=5)
    db.commit()
    db.close()
    assert admin.get("/api/admin/users").status_code == 200
    admin.put("/api/admin/settings/session", json={"minutes": 60, "privileged_minutes": 0, "privileged_roles": []})
    db = next(get_db())
    seen = db.query(SessionToken).first().last_seen_at
    db.close()
    admin.get("/api/notifications")  # طلب دوري لا يحدّث آخر نشاط
    db = next(get_db())
    assert db.query(SessionToken).first().last_seen_at == seen
    db.close()


# ---------- I11 / s9: صحة النظام ----------

def test_system_health_signals_and_warnings(admin, monkeypatch):
    from marsad.core import security_mw

    monkeypatch.setattr(security_mw, "slowest", lambda: [{"route": "POST /{path:path}", "count": 4, "p95_ms": 9, "max_ms": 9},
                                                         {"route": "GET /api/claims", "count": 2, "p95_ms": 5, "max_ms": 6}])
    h = admin.get("/api/admin/system-health").json()
    assert {"memory", "stuck", "growth", "search", "backups", "warnings", "mode"} <= set(h)
    assert [r["route"] for r in h["slowest"]] == ["GET /api/claims"]  # مسار الواجهة العام لا يُعرض
    assert h["memory"]["rss"] and h["growth"]["samples"] == 1
    # العامل لم يعمل: تنبيه بما يُفعل
    assert any("المهام في الخلفية لا تعمل" in w["text"] and w["fix"] for w in h["warnings"])


def test_search_lag_warning_and_rebuild(admin, monkeypatch):
    from marsad import search, search_health

    _claim(admin, "ادعاء في القاعدة وليس في الفهرس")
    monkeypatch.setenv("MARSAD_MEILI_URL", "http://127.0.0.1:9")
    monkeypatch.setattr(search_health, "index_count", lambda kind: 0)
    h = admin.get("/api/admin/system-health").json()
    claims = next(k for k in h["search"]["kinds"] if k["kind"] == "claims")
    assert claims["lag"] >= 1 and any("فهرس البحث متأخر" in w["text"] for w in h["warnings"])
    called = {}
    monkeypatch.setattr(search, "rebuild", lambda db, kinds=None: called.setdefault("kinds", kinds) or {k: 1 for k in kinds})
    from marsad.db import get_db

    db = next(get_db())
    r = search_health.reconcile(db)
    db.close()
    assert r["ok"] and "claims" in called["kinds"]


def test_diagnostics_zip_has_scrubbed_logs_and_no_data(admin):
    import io

    from marsad.core.paths import ensure_storage

    logs = ensure_storage().logs
    logs.mkdir(parents=True, exist_ok=True)
    (logs / "server.log").write_text("خطأ من المرسل 0791234567 و someone@example.com على المنفذ 8080\n", encoding="utf-8")
    _claim(admin, "نص شائعة سري لا يظهر في التشخيص")
    r = admin.get("/api/admin/system-health/diagnostics")
    assert r.status_code == 200 and r.headers["content-type"] == "application/zip"
    with zipfile.ZipFile(io.BytesIO(r.content)) as z:
        log = z.read("logs/server.log").decode()
        everything = b"".join(z.read(n) for n in z.namelist()).decode()
    assert "0791234567" not in log and "someone@example.com" not in log and "8080" in log
    assert "نص شائعة سري" not in everything
    assert any(x["action"] == "system.diagnostics" for x in admin.get("/api/admin/audit").json())


def test_log_scrub_and_rotation(tmp_path):
    import logging

    from marsad.core import logs

    assert logs.scrub("اتصل على +962 79 123 4567 أو a.b@x.jo؛ الطلب 404 في 12:30") == "اتصل على [رقم] أو [بريد]؛ الطلب 404 في 12:30"
    h = logs.setup(tmp_path, level=logging.INFO)
    try:
        assert h.maxBytes == logs.MAX_BYTES and h.backupCount == logs.BACKUPS
        logging.getLogger("marsad.test").warning("رقم المرسل %s", "0791234567")
        h.flush()
        assert "[رقم]" in (tmp_path / logs.FILE).read_text(encoding="utf-8")
    finally:
        logging.getLogger().removeHandler(h)


def test_storage_card_shows_absolute_paths(admin):
    from marsad.core.paths import ensure_storage

    st = admin.get("/api/admin/storage").json()
    assert st["data_path"] == str(ensure_storage().root.resolve()) and st["data_path"].startswith("/")


# ---------- N1: جرّب الاسترداد في نسخة مؤقتة ----------

def test_restore_drill_restores_into_temp_db(admin, monkeypatch):
    monkeypatch.setenv("MARSAD_JOBS_INLINE", "1")
    _claim(admin, "ادعاء يُسترد تجريبيًا")
    assert admin.post("/api/admin/backup/packages/daily/drill").status_code == 422  # لا نسخة بعد
    admin.post("/api/admin/backup/packages/daily/run")
    r = admin.post("/api/admin/backup/packages/daily/drill").json()
    assert r["status"] == "done" and r["result"]["ok"] is True, r["result"]
    h = admin.get("/api/admin/backup/health").json()
    d = next(p for p in h["packages"] if p["id"] == "daily")
    assert d["last_drill_ok"] is True and d["last_drill_ok_at"] and "نسخة مؤقتة" in d["last_drill_message"]
    from marsad.core.paths import ensure_storage

    assert not list(ensure_storage().tmp.glob("marsad-drill-*"))  # لا يبقى شيء


# ---------- s9-2: فتح ملف النقل من الواجهة ----------

def _bundle(admin, tmp_path):
    from marsad import transfer
    from marsad.db import get_engine

    _claim(admin, "شائعة تنتقل إلى الجهاز الجديد")
    out = tmp_path / "move.marsad"
    transfer.export_bundle(get_engine(), out, "عبارة النقل الطويلة")
    return out


def test_setup_screen_opens_transfer_file(admin, make_client, tmp_path, monkeypatch):
    monkeypatch.setenv("MARSAD_JOBS_INLINE", "1")
    bundle = _bundle(admin, tmp_path)
    # جهاز جديد: قاعدة فارغة
    from marsad.db import get_engine

    eng = get_engine()
    from marsad import transfer

    with eng.begin() as conn:
        for t in reversed(transfer._tables()):
            conn.execute(t.delete())
    c = make_client()
    assert c.get("/api/setup").json()["needs_setup"] is True
    with open(bundle, "rb") as f:
        bad = c.post("/api/setup/import", files={"file": ("move.marsad", f.read())}, data={"passphrase": "عبارة خاطئة تمامًا"})
    assert bad.json()["status"] == "error" and "غير صحيحة" in bad.json()["error"]
    with open(bundle, "rb") as f:
        r = c.post("/api/setup/import", files={"file": ("move.marsad", f.read())}, data={"passphrase": "عبارة النقل الطويلة"}).json()
    assert r["status"] == "done" and r["result"]["records"] > 0
    assert c.get(f"/api/transfer-import/{r['job']}").json()["status"] == "done"
    assert c.get("/api/setup").json()["needs_setup"] is False
    # الحسابات من الملف: المدير يدخل بكلمة سرّه القديمة
    assert c.post("/api/auth/login", json={"email": ADMIN["email"], "password": ADMIN["password"]}).status_code == 200
    # بعد الإعداد لا يقبل الاستيراد العام
    with open(bundle, "rb") as f:
        again = c.post("/api/setup/import", files={"file": ("move.marsad", f.read())}, data={"passphrase": "عبارة النقل الطويلة"})
    assert again.status_code == 409


def test_admin_import_replaces_everything_after_safety_copy(admin, tmp_path, monkeypatch):
    monkeypatch.setenv("MARSAD_JOBS_INLINE", "1")
    bundle = _bundle(admin, tmp_path)
    _claim(admin, "شائعة بعد الملف ستُستبدل")
    data = {"passphrase": "عبارة النقل الطويلة", "password": ADMIN["password"], "confirm": "لا"}
    with open(bundle, "rb") as f:
        assert admin.post("/api/admin/transfer/import", files={"file": ("move.marsad", f.read())}, data=data).status_code == 422
    with open(bundle, "rb") as f:
        r = admin.post("/api/admin/transfer/import", files={"file": ("move.marsad", f.read())}, data={**data, "confirm": "استبدل"}).json()
    assert r["status"] == "done" and r["safety_copy"].endswith(".marsad"), r
    # الجلسات انتهت: يدخل من جديد بحسابات الملف
    assert admin.get("/api/me").status_code == 401
    assert admin.post("/api/auth/login", json={"email": ADMIN["email"], "password": ADMIN["password"]}).status_code == 200
    texts = [c["text"] for c in admin.get("/api/claims").json()["items"]] if isinstance(admin.get("/api/claims").json(), dict) else []
    assert not any("ستُستبدل" in t for t in texts)
    assert any(b["name"] == r["safety_copy"] for b in admin.get("/api/admin/backups").json())


def test_transfer_does_not_carry_login_sessions(admin, tmp_path):
    from marsad import transfer

    assert "sessions" not in {t.name for t in transfer._tables()}


def test_own_daily_backup_restores_without_typing_passphrase(admin):
    """s9-6: نسخة الباقة على الجهاز نفسه: البرنامج يعرف عبارتها."""
    from marsad.db import get_db
    from marsad.models.claims import Claim

    cid = _claim(admin, "شائعة في النسخة اليومية")
    admin.post("/api/admin/backup/packages/daily/run")
    p = next(x for x in admin.get("/api/admin/backup/packages").json() if x["id"] == "daily")
    info = admin.post("/api/admin/backup/inspect", json={"path": p["last_file"]}).json()
    assert info["encrypted"] is True and info["passphrase_known"] is True
    db = next(get_db())
    db.delete(db.get(Claim, cid))
    db.commit()
    db.close()
    r = admin.post("/api/admin/backup/restore", json={"path": p["last_file"], "items": ["db:claims"], "mode": "merge"})
    assert r.status_code == 200 and r.json()["summary"]["added"] >= 1, r.text


# ---------- I5: مفتاح دفتر المصادر بكلفة تجزئة الدخول نفسها، وإعادة التغليف بصمت ----------

def test_vault_kdf_upgraded_transparently(admin, make_client):
    from marsad.db import get_db
    from marsad.desk import vault
    from marsad.models import User

    db = next(get_db())
    u = db.query(User).filter(User.email == ADMIN["email"]).one()
    assert u.contacts_priv_pw.startswith("s2:")  # الدفاتر الجديدة بالصيغة الأقوى
    pub = u.contacts_pub
    priv = vault._unwrap_priv(u.contacts_priv_pw, ADMIN["password"])
    # دفتر من الإصدار السابق: مغلّف بـ scrypt الأضعف
    import os

    salt = os.urandom(16)
    u.contacts_priv_pw = "s1:" + vault._b64(salt) + ":" + vault._seal(vault._kdf(ADMIN["password"], salt), priv, b"marsad-vault-priv")
    db.commit()
    db.close()
    c = make_client()
    assert c.post("/api/auth/login", json={"email": ADMIN["email"], "password": ADMIN["password"]}).status_code == 200
    db = next(get_db())
    u = db.query(User).filter(User.email == ADMIN["email"]).one()
    assert u.contacts_priv_pw.startswith("s2:") and u.contacts_pub == pub  # المفتاح نفسه، تغليف أقوى
    assert vault._unwrap_priv(u.contacts_priv_pw, ADMIN["password"]) == priv
    db.close()


# ---------- I10: جدول كبير يُكتب صفًا صفًا ----------

def test_big_xlsx_written_streamed(monkeypatch):
    import io

    from openpyxl import load_workbook

    from marsad.core import exports

    monkeypatch.setattr(exports, "BIG_XLSX", 10)
    t = exports.Table("جدول كبير", [("n", "الرقم"), ("t", "النص")], [{"n": i, "t": f"سطر {i}"} for i in range(50)])
    from zoneinfo import ZoneInfo

    ctx = exports.Ctx(tz=ZoneInfo("Asia/Amman"))
    raw = exports.to_xlsx(t, ctx)
    ws = load_workbook(io.BytesIO(raw)).active
    assert ws.sheet_view.rightToLeft and ws.cell(3, 1).value == "الرقم" and ws.cell(53, 2).value == "سطر 49"
