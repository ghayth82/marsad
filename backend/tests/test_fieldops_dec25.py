"""K4 (25 ديسمبر): العمل الميداني والأجهزة المتواضعة والموثوقية."""

from __future__ import annotations

import base64
import hashlib
import io
import json
import threading
import zipfile
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest


def _db():
    from marsad.db import get_db

    return next(get_db())


# ---------- B1: الموقع في «التقط من الميدان» ----------

def test_field_page_allows_geolocation_others_do_not(admin):
    assert "geolocation=(self)" in admin.get("/field").headers["permissions-policy"]
    assert "geolocation=()" in admin.get("/").headers["permissions-policy"]
    assert "geolocation=()" in admin.get("/api/me").headers["permissions-policy"]


# ---------- B4: الجهاز دون إنترنت ----------

def _sources(db, n):
    from marsad.models.monitoring import Outlet, Source

    o = Outlet(name="جهة", website="")
    db.add(o)
    db.flush()
    out = []
    for i in range(n):
        s = Source(outlet_id=o.id, url=f"https://s{i}.example/feed", kind="rss", read_url=f"https://s{i}.example/feed")
        db.add(s)
        out.append(s)
    db.commit()
    return out


def test_offline_device_one_alert_not_one_per_source(admin, monkeypatch):
    from sqlalchemy import select

    from marsad.models.engines import Notification
    from marsad.monitor import fetch, readers
    from marsad.monitor.service import check_source
    from marsad.ops import netstate

    def dead(url, meta):
        raise fetch.FetchError.of("dns", "getaddrinfo failed")

    monkeypatch.setitem(readers.READERS, "rss", dead)
    monkeypatch.setattr(netstate, "PROBE", lambda: False)
    db = _db()
    srcs = _sources(db, 25)
    for _ in range(3):
        for s in srcs:
            r = check_source(db, s)
            assert r.get("offline") is True
        db.commit()
    kinds = [n.kind for n in db.scalars(select(Notification))]
    assert kinds.count("device.offline") == 1 and "source.error" not in kinds
    assert all(s.consecutive_errors == 0 and s.status != "error" for s in srcs)
    # المهلة تطول، ثم يعود الاتصال: تنبيه واحد بالمدة، والفحص على دفعات
    now = datetime.now(timezone.utc)
    assert netstate.tick(db, now) == "offline"  # قبل الموعد: لا فحص
    assert netstate.tick(db, now + timedelta(minutes=2)) == "offline"
    st = netstate.state(db)
    assert st["step"] == 1
    monkeypatch.setattr(netstate, "PROBE", lambda: True)
    assert netstate.tick(db, now + timedelta(minutes=10)) == "online"
    db.commit()
    back = [n.text for n in db.scalars(select(Notification).where(Notification.kind == "device.online"))]
    assert len(back) == 1 and "25 مصدرًا" in back[0] and "عاد الاتصال" in back[0]
    assert netstate.catchup_limit(db, now + timedelta(minutes=11)) == 5
    assert netstate.catchup_limit(db, now + timedelta(minutes=30)) is None
    db.close()


def test_site_down_while_device_online_still_counts(admin, monkeypatch):
    from marsad.monitor import fetch, readers
    from marsad.monitor.service import check_source
    from marsad.ops import netstate

    monkeypatch.setitem(readers.READERS, "rss", lambda u, m: (_ for _ in ()).throw(fetch.FetchError.of("dns", "x")))
    monkeypatch.setattr(netstate, "PROBE", lambda: True)
    db = _db()
    (s,) = _sources(db, 1)
    for _ in range(3):
        check_source(db, s)
    db.commit()
    assert s.status == "error" and s.consecutive_errors == 3
    db.close()


def test_monitor_tick_skips_when_offline(admin, monkeypatch):
    from marsad import tasks
    from marsad.ops import netstate

    db = _db()
    _sources(db, 2)
    netstate._put(db, netstate.STATE_KEY, {"offline_since": datetime.now(timezone.utc).isoformat(),
                                           "next_at": (datetime.now(timezone.utc) + timedelta(minutes=5)).isoformat()})
    db.commit()
    db.close()
    deferred = []
    monkeypatch.setattr(tasks.check_source_task, "configure", lambda **k: type("X", (), {"defer": lambda self, **kw: deferred.append(kw)})())
    assert tasks.monitor_tick(timestamp=0) == 0 and not deferred
    assert tasks.monitor_recheck(timestamp=0) == {"offline": 1}


# ---------- I2: اتصال محدود، الطلب المشروط، استهلاك البيانات ----------

class _Cond:
    def __init__(self):
        self.hits = []
        srv = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                srv.hits.append(self.headers.get("If-None-Match"))
                if self.path == "/robots.txt":
                    self.send_response(404)
                    self.end_headers()
                    return
                if self.headers.get("If-None-Match") == '"v1"':
                    self.send_response(304)
                    self.end_headers()
                    return
                body = ("<html><head><title>خبر</title></head><body><article><p>" + "نص الخبر الكامل هنا. " * 30
                        + "</p></article></body></html>").encode()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("ETag", '"v1"')
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()


def test_recheck_uses_conditional_request_and_counts_bytes(admin, monkeypatch):
    from marsad.models.monitoring import Item
    from marsad.monitor import fetch
    from marsad.monitor.service import recheck_item
    from marsad.ops import netstate

    monkeypatch.setattr(fetch, "HOST_DELAY", 0)
    fetch._robots.clear()
    site = _Cond()
    db = _db()
    (s,) = _sources(db, 1)
    it = Item(source_id=s.id, outlet_id=s.outlet_id, url=site.url + "/n/1", title="خبر", text="قديم", content_hash="x",
              version=1, captured_at=datetime.now(timezone.utc), meta={})
    db.add(it)
    db.commit()
    before = netstate.usage(db)["day_bytes"]
    assert recheck_item(db, it) == "edit"
    db.commit()
    assert it.meta["recheck"]["etag"] == '"v1"'
    assert recheck_item(db, it) == "same"  # 304: لم تتغير ولم تُرسل الصفحة
    assert site.hits[-1] == '"v1"'
    assert netstate.usage(db)["day_bytes"] > before
    netstate.flush_usage(db)
    db.commit()
    assert netstate.usage(db)["day_bytes"] > 0
    site.server.shutdown()
    db.close()


def test_metered_slows_sources_and_limits_rechecks_and_downloads(admin, monkeypatch):
    from marsad.models.claims import Claim, ClaimItem
    from marsad.models.monitoring import Item
    from marsad.monitor.service import due_sources, items_to_recheck

    db = _db()
    (s,) = _sources(db, 1)
    now = datetime.now(timezone.utc)
    s.last_checked_at = now - timedelta(minutes=20)  # كل 15 دقيقة عادةً
    a = Item(source_id=s.id, outlet_id=s.outlet_id, url="https://x.example/a", title="a", text="", content_hash="a", version=1,
             captured_at=now - timedelta(hours=3), meta={})
    b = Item(source_id=s.id, outlet_id=s.outlet_id, url="https://x.example/b", title="b", text="", content_hash="b", version=1,
             captured_at=now - timedelta(hours=3), meta={})
    db.add_all([a, b])
    db.flush()
    c = Claim(text="ادعاء")
    db.add(c)
    db.flush()
    db.add(ClaimItem(claim_id=c.id, item_id=b.id))
    db.commit()
    assert [x.id for x in due_sources(db, now)] == [s.id]
    assert {x.id for x in items_to_recheck(db, now)} == {a.id, b.id}
    r = admin.put("/api/admin/ops/metered", json={"mode": "on"})
    assert r.status_code == 200 and r.json()["metered"] is True
    db.commit()  # ينهي قراءة الجلسة السابقة (SQLite)
    assert due_sources(db, now) == []  # ×4: بعد ساعة
    assert [x.id for x in items_to_recheck(db, now)] == [b.id]  # المرتبطة بشائعة وحدها
    assert admin.post("/api/engines/local/x/download").status_code == 409
    assert admin.put("/api/admin/ops/metered", json={"mode": "bad"}).status_code == 422
    db.close()


def test_clock_skew_from_date_headers():
    from email.utils import format_datetime

    from marsad.ops import netstate

    netstate._skews.clear()
    off = datetime.now(timezone.utc) - timedelta(hours=3)
    for _ in range(6):
        netstate.note_date_header(format_datetime(off, usegmt=True))
    c = netstate.clock()
    assert c["bad"] and "متقدمة" in c["text"] and "3 ساعات" in c["text"]
    netstate._skews.clear()


# ---------- B5/B9: الصيانة الفائتة وتنظيف الطابور ----------

def test_missed_maintenance_runs_on_next_start(admin, monkeypatch):
    from marsad.ops import maintenance

    ran = []
    fake = tuple(maintenance.Task(t.id, t.name, t.at, t.heavy, (lambda tid: lambda db: ran.append(tid) or 1)(t.id))
                 for t in maintenance.TASKS)
    monkeypatch.setattr(maintenance, "TASKS", fake)
    db = _db()
    # البرنامج بدأ للتو: الخفيفة فقط (تذكير طلبات المعلومات يعمل في أول تشغيل)
    maintenance.run_due(db, warm=False)
    assert "foi-reminders" in ran and "restore-drill" not in ran
    ran.clear()
    maintenance.run_due(db, warm=True)
    assert set(ran) == {t.id for t in fake if t.heavy}
    ran.clear()
    maintenance.run_due(db, warm=True)
    assert ran == []  # لا شيء فاته موعده
    # الحاسوب كان مطفأً ليلة كاملة: كل مهمة تعمل مرة عند التشغيل التالي
    later = datetime.now(timezone.utc) + timedelta(days=1, hours=1)
    maintenance.run_due(db, now=later, warm=True)
    assert sorted(ran) == sorted(t.id for t in fake)
    s = maintenance.summary(db)
    assert s["last"] and not s["failed"]
    db.close()


def test_failed_maintenance_task_is_recorded_and_others_run(admin, monkeypatch):
    from marsad.ops import maintenance

    def boom(db):
        raise RuntimeError("عطل")

    fake = (maintenance.Task("a", "أ", "03:00", False, boom), maintenance.Task("b", "ب", "03:00", False, lambda db: 2))
    monkeypatch.setattr(maintenance, "TASKS", fake)
    db = _db()
    assert maintenance.run_due(db, warm=True) == {"a": False, "b": True}
    assert maintenance.summary(db)["failed"] == ["أ"]
    db.close()


@pytest.mark.skipif(not (__import__("os").environ.get("MARSAD_TEST_DATABASE_URL") or "").startswith("postgresql"),
                    reason="يحتاج PostgreSQL")
def test_prune_jobs_on_postgres(app_env):
    from sqlalchemy import text

    from marsad.db import get_engine, init_engine, migrate
    from marsad.ops import maintenance
    from marsad.tasks import ensure_queue_schema

    init_engine()
    migrate()
    ensure_queue_schema(get_engine())
    with get_engine().begin() as c:
        c.execute(text("INSERT INTO procrastinate_jobs (queue_name, task_name, args, status) "
                       "SELECT 'fast', 'system.heartbeat', '{}'::jsonb, 'succeeded' FROM generate_series(1, 10000)"))
        c.execute(text("INSERT INTO procrastinate_events (job_id, type, at) SELECT id, 'succeeded', now() - interval '3 days' "
                       "FROM procrastinate_jobs"))
        c.execute(text("INSERT INTO procrastinate_jobs (queue_name, task_name, args, status) VALUES ('fast','x','{}','succeeded')"))
        c.execute(text("INSERT INTO procrastinate_events (job_id, type, at) SELECT max(id), 'succeeded', now() FROM procrastinate_jobs"))
    db = _db()
    r = maintenance.prune_jobs(db)
    assert r["deleted"] == 10000 and r["left"] == 1
    db.close()


# ---------- B7/I7: النسخ إلى قرص خارجي ----------

def _mine(ids, pid):
    return [x for x in ids if x == pid]


def test_missed_usb_backup_retries_when_drive_returns(admin, tmp_path, monkeypatch):
    from marsad import backups

    usb = tmp_path / "usb"
    body = {"name": "إلى الذاكرة", "items": ["db:accounts"], "dest": str(usb), "schedule": {"kind": "daily", "time": "03:00"},
            "keep": 3, "encrypt": False}
    db = _db()
    pkg = backups.upsert(db, body, None)
    db.commit()
    # القرص غير موصول: لا محاولة فاشلة كل خمس دقائق، بل انتظار بتنبيه واحد
    monkeypatch.setattr(backups, "disk_available", lambda p: Path(p).exists())
    assert _mine(backups.due(db), pkg["id"]) == []
    assert _mine(backups.due(db), pkg["id"]) == []
    from sqlalchemy import select

    from marsad.models.engines import Notification

    assert len([n for n in db.scalars(select(Notification)) if "غير موصول" in n.text]) == 1
    p = next(x for x in backups.packages(db) if x["id"] == pkg["id"])
    assert p["waiting_drive"] is True and not p.get("last_run_at")
    usb.mkdir()  # وُصل القرص
    assert _mine(backups.due(db), pkg["id"]) == [pkg["id"]]
    r = backups.run_package(db, pkg["id"])
    assert r["ok"]
    p = next(x for x in backups.packages(db) if x["id"] == pkg["id"])
    assert p["last_status"] == "ok" and p["waiting_drive"] is False and p["target_rel"]
    assert (usb / backups.ROOT_NAME / "marsad-backup-id.json").exists()
    assert any("يمكنك نزعه بأمان" in n.text for n in db.scalars(select(Notification)))
    assert _mine(backups.due(db), pkg["id"]) == []
    db.close()


def test_backup_error_keeps_slot_open_and_retries_after_5_minutes(admin, tmp_path, monkeypatch):
    from marsad import backups

    db = _db()
    pkg = backups.upsert(db, {"name": "تجربة", "items": ["db:accounts"], "dest": str(tmp_path), "schedule": {"kind": "daily", "time": "03:00"},
                              "keep": 3, "encrypt": False}, None)
    db.commit()
    monkeypatch.setattr(backups, "create_backup", lambda *a, **k: (_ for _ in ()).throw(backups.BackupError("القرص ممتلئ")))
    assert not backups.run_package(db, pkg["id"])["ok"]
    p = next(x for x in backups.packages(db) if x["id"] == pkg["id"])
    assert p["last_status"] == "error" and not p.get("last_run_at") and p["last_attempt_at"]
    assert _mine(backups.due(db), pkg["id"]) == []  # قبل خمس دقائق
    later = datetime.now(timezone.utc) + timedelta(minutes=6)
    assert _mine(backups.due(db, later), pkg["id"]) == [pkg["id"]]
    backups.run_package(db, pkg["id"])  # فشل ثانٍ: لا تنبيه ثانٍ
    from sqlalchemy import select

    from marsad.models.engines import Notification

    assert len([n for n in db.scalars(select(Notification)) if n.kind == "backup.failed"]) == 1
    db.close()


def test_drive_found_by_marker_under_another_letter(admin, tmp_path, monkeypatch):
    from collections import namedtuple

    from marsad import backups
    from marsad.ops import drives

    Part = namedtuple("Part", "device mountpoint fstype opts")
    e, f = tmp_path / "E", tmp_path / "F"
    e.mkdir()
    monkeypatch.setattr(drives, "_parts", lambda: [Part("e", str(e), "exfat", "rw,removable"), Part("f", str(f), "exfat", "rw,removable")])
    db = _db()
    pkg = backups.upsert(db, {"name": "ذاكرة", "items": ["db:accounts"], "dest": str(e / "نسخ"), "schedule": {"kind": "daily", "time": "03:00"},
                              "keep": 3, "encrypt": False}, None)
    db.commit()
    assert backups.run_package(db, pkg["id"])["ok"]
    p = next(x for x in backups.packages(db) if x["id"] == pkg["id"])
    assert p["target_removable"] is True and p["target_rel"] == str(Path("نسخ") / backups.ROOT_NAME)
    # الذاكرة نفسها تعود باسم F
    e.rename(f)
    db.close()
    db = _db()
    rows = [dict(r, last_run_at=None) if r["id"] == pkg["id"] else r for r in backups.packages(db)]
    backups._save(db, rows)
    db.commit()
    assert _mine(backups.due(db), pkg["id"]) == [pkg["id"]]
    p = next(x for x in backups.packages(db) if x["id"] == pkg["id"])
    assert p["dest"] == str(f / "نسخ")
    db.close()


def test_external_backup_reminder(admin):
    w = admin.get("/api/admin/backup/health").json()["warnings"]
    assert any(x["kind"] == "no_external" for x in w)
    s = admin.get("/api/ops/status").json()
    assert s["backup_reminder"]["kind"] == "no_external"


# ---------- B10: السجل لا يمسح الأوقات ----------

def test_log_scrub_keeps_timestamps_and_ids():
    from marsad.core import logs

    assert logs.scrub("monitor.tick[70](timestamp=1735123456)") == "monitor.tick[70](timestamp=1735123456)"
    assert logs.scrub("job 1735123456 done 2026-12-25 10:00:00") == "job 1735123456 done 2026-12-25 10:00:00"
    assert logs.scrub("رقم 0791234567 و00962791234567 و+962 79 123 4567") == "رقم [رقم] و[رقم] و[رقم]"


# ---------- الإصدار ----------

def test_version_everywhere(admin):
    from marsad.version import info, newer

    v = info()["version"]
    assert v and v == (Path(__file__).parents[1] / "marsad" / "VERSION").read_text().strip()
    h = admin.get("/api/health")
    assert h.json()["version"] == v and h.headers["x-marsad-version"] == v
    z = zipfile.ZipFile(io.BytesIO(admin.get("/api/admin/system-health/diagnostics").content))
    assert json.loads(z.read("health.json"))["version"]["version"] == v
    sh = admin.get("/api/admin/system-health").json()
    assert sh["ops"]["version"]["version"] == v
    assert newer("0.2.0", "0.1.9") and newer("0.10.0", "0.9.0") and not newer("0.1.0", "0.1.0")


# ---------- D5: التحديث من ملف وقناة الإصدارات ----------

def _update_file(tmp: Path, version="9.0.0", key=None, tamper=False) -> Path:
    files = {"marsad-server/marsad-server.exe": b"MZ new server", "web/index.html": b"<html>new</html>"}
    manifest = {"app": "marsad", "version": version, "created_at": "2026-12-25", "notes": "تحسينات",
                "files": {k: hashlib.sha256(v).hexdigest() for k, v in files.items()}}
    raw = json.dumps(manifest).encode()
    p = tmp / f"Marsad-{version}.marsad-update"
    with zipfile.ZipFile(p, "w") as z:
        z.writestr("manifest.json", raw)
        for k, v in files.items():
            z.writestr(k, v + (b"x" if tamper and k.startswith("web") else b""))
        if key is not None:
            z.writestr("signature.json", json.dumps({"sig": base64.b64encode(key.sign(raw)).decode()}))
    return p


def _upload(admin, p: Path, fp=""):
    return admin.post("/api/admin/updates/inspect", files={"file": (p.name, p.read_bytes())}, data={"fingerprint": fp})


def test_update_file_needs_matching_fingerprint_then_stages_and_rolls_back(admin, tmp_path):
    from marsad.core import jobs
    from marsad.ops import updates

    p = _update_file(tmp_path)
    sha = hashlib.sha256(p.read_bytes()).hexdigest()
    r = _upload(admin, p).json()
    assert not r["ok"] and r["version"] == "9.0.0" and any("البصمة" in x for x in r["problems"])
    r = _upload(admin, p, "0000").json()
    assert not r["ok"] and any("لا تطابق" in x for x in r["problems"])
    r = _upload(admin, p, r["fingerprint"]).json()  # البصمة بمجموعات من أربعة كما تُعرض
    assert r["ok"] and r["sha256"] == sha
    assert admin.post("/api/admin/updates/apply", json={"file": p.name, "fingerprint": sha, "password": "خطأ"}).status_code == 403
    j = admin.post("/api/admin/updates/apply", json={"file": p.name, "fingerprint": sha, "password": "correct-horse-1"}).json()
    j = jobs.wait(j["job"], 60)
    assert j["status"] == "done", j
    a = updates.active()
    assert a["state"] == "pending" and a["version"] == "9.0.0" and Path(a["safety_backup"]).exists()
    assert (updates.updates_dir() / "versions" / "9.0.0" / "web" / "index.html").read_bytes() == b"<html>new</html>"
    r = admin.post("/api/admin/updates/rollback", json={"password": "correct-horse-1"})
    assert r.status_code == 200 and updates.active()["state"] == "cancelled"  # لم يُعد التشغيل بعد: إلغاء فقط
    a = updates.active()
    a["state"] = "active"
    updates._write_active(a)
    assert admin.post("/api/admin/updates/rollback", json={"password": "correct-horse-1"}).json()["state"] == "rollback"
    acts = [x["action"] for x in admin.get("/api/admin/audit").json()["rows"]] if "rows" in admin.get("/api/admin/audit").json() else []
    assert not acts or {"update.staged", "update.rollback"} <= set(acts)


def test_update_signature_and_tamper(admin, tmp_path):
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

    key = Ed25519PrivateKey.generate()
    pub = base64.b64encode(key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)).decode()
    assert admin.put("/api/admin/updates/keys", json={"keys": ["ليس مفتاحًا"]}).status_code == 422
    assert admin.put("/api/admin/updates/keys", json={"keys": [pub]}).status_code == 403  # كلمة المرور (27 ديسمبر، r3 #9)
    assert admin.put("/api/admin/updates/keys", json={"keys": [pub], "password": "correct-horse-1"}).json()["public_keys"] == 1
    ok = _upload(admin, _update_file(tmp_path, key=key)).json()
    assert ok["ok"] and ok["signed"]
    other = Ed25519PrivateKey.generate()
    bad = _upload(admin, _update_file(tmp_path, "9.1.0", key=other)).json()
    assert not bad["ok"] and any("التوقيع" in x for x in bad["problems"])
    tampered = _upload(admin, _update_file(tmp_path, "9.2.0", key=key, tamper=True)).json()
    assert tampered["ok"]  # الملف كله موقّع، والبصمة الداخلية تُفحص عند الفك
    old = _upload(admin, _update_file(tmp_path, "0.0.1", key=key)).json()
    assert not old["ok"] and any("ليس أحدث" in x for x in old["problems"])


def test_update_tampered_member_refused_on_stage(admin, tmp_path):
    from marsad.ops import updates

    p = _update_file(tmp_path, tamper=True)
    sha = hashlib.sha256(p.read_bytes()).hexdigest()
    db = _db()
    with pytest.raises(updates.UpdateError, match="لا يطابق بصمته"):
        updates.stage(db, p, sha, safety=tmp_path / "safety.marsad")
    assert updates.active().get("state") != "pending"
    db.close()


def test_release_channel_off_by_default_and_sends_nothing_identifying(admin, monkeypatch):
    from marsad.monitor import fetch

    s = admin.get("/api/admin/ops").json()["updates"]
    assert s["channel"]["url"] == "" and not s["channel"]["available"]
    assert admin.post("/api/admin/updates/check").status_code == 409
    assert admin.put("/api/admin/updates/channel", json={"url": "http://x.example/latest.json"}).status_code == 422
    seen = {}

    class R:
        content = json.dumps({"version": "9.9.9", "notes": "جديد", "files": [{"kind": "update", "sha256": "ab" * 32}]}).encode()

    def get(url, **kw):
        seen["url"], seen["kw"] = url, kw
        return R()

    monkeypatch.setattr(fetch, "get", get)
    assert admin.put("/api/admin/updates/channel", json={"url": "https://releases.example/latest.json",
                                                         "password": "correct-horse-1"}).status_code == 200
    r = admin.post("/api/admin/updates/check").json()
    assert r["channel"]["available"] and r["channel"]["latest"]["version"] == "9.9.9"
    assert seen["url"] == "https://releases.example/latest.json" and "?" not in seen["url"]
    assert admin.get("/api/ops/status").json()["update_available"]["version"] == "9.9.9"


def test_update_on_server_uses_command(admin, tmp_path, monkeypatch):
    from marsad.config import get_settings
    from marsad.ops import updates

    monkeypatch.setenv("MARSAD_MODE", "server")
    get_settings.cache_clear()
    db = _db()
    with pytest.raises(updates.UpdateError, match="marsad update"):
        updates.stage(db, _update_file(tmp_path), "")
    db.close()
    get_settings.cache_clear()


# ---------- I8: النسخة خارج الخادم ----------

def test_offsite_pull_mirrors_server_package_and_resumes(admin, tmp_path, monkeypatch):
    from marsad import backups
    from marsad.config import get_settings
    from marsad.ops import offsite

    # «الخادم»: باقة فيها ملفان
    db = _db()
    folder = backups.pkg_dir(next(p for p in backups.packages(db) if p["id"] == "daily"))
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"نسخة - 1{backups.EXT}").write_bytes(b"A" * 5000)
    (folder / "ملفات").mkdir(exist_ok=True)
    (folder / "ملفات" / "blob").write_bytes(b"B" * 3000)
    db.close()
    assert admin.post("/api/admin/offsite/serve/token").status_code == 409  # على الحاسوب لا يُنشأ رمز
    monkeypatch.setenv("MARSAD_MODE", "server")
    get_settings.cache_clear()
    token = admin.post("/api/admin/offsite/serve/token").json()["token"]
    monkeypatch.delenv("MARSAD_MODE")
    get_settings.cache_clear()
    assert admin.get("/api/offsite/manifest").status_code == 401
    assert admin.get("/api/offsite/manifest", headers={"Authorization": "Bearer wrong"}).status_code == 401
    m = admin.get("/api/offsite/manifest", headers={"Authorization": f"Bearer {token}"}).json()
    assert {f["path"] for f in m["files"]} == {f"نسخة - 1{backups.EXT}", "ملفات/blob"}
    assert admin.get("/api/offsite/file", params={"path": "../x"}, headers={"Authorization": f"Bearer {token}"}).status_code == 404
    rng = admin.get("/api/offsite/file", params={"path": "ملفات/blob"}, headers={"Authorization": f"Bearer {token}", "Range": "bytes=1000-"})
    assert rng.status_code == 206 and len(rng.content) == 2000
    # «الحاسوب» يسحب (الخادم نفسه هنا عبر عميل الاختبار)
    monkeypatch.setattr(offsite, "_client", lambda s: _NoClose(admin))
    assert admin.put("/api/admin/offsite/pull", json={"url": "http://127.0.0.1", "token": token}).json()["has_token"]
    # تنزيل انقطع سابقًا: يُستأنف
    root = offsite.dest_root()
    (root / "ملفات").mkdir(parents=True, exist_ok=True)
    (root / "ملفات" / "blob.part").write_bytes(b"B" * 1000)
    db = _db()
    r = offsite.pull(db)
    assert r["ok"] and (root / "ملفات" / "blob").read_bytes() == b"B" * 3000 and r["bytes"] == 5000 + 2000
    assert offsite.pull(db)["bytes"] == 0  # لا جديد
    assert not offsite.due(db)
    db.close()
    h = admin.get("/api/admin/ops").json()["offsite"]
    assert h["pull"]["last_ok_at"] and h["serve"]["last_pull_at"]


class _NoClose:
    def __init__(self, c):
        self.c = c

    def __enter__(self):
        return self.c

    def __exit__(self, *a):
        return False


# ---------- I5: حارس مكان البيانات ----------

def test_data_folder_refuses_cloud_sync(admin, tmp_path, monkeypatch):
    monkeypatch.setenv("OneDrive", str(tmp_path / "OneDrive - شركة"))
    r = admin.post("/api/admin/storage", json={"data_dir": str(tmp_path / "OneDrive - شركة" / "Marsad")})
    assert r.status_code == 422 and "OneDrive" in r.json()["detail"]
    (tmp_path / "dbx").mkdir()
    (tmp_path / "dbx" / ".dropbox").write_text("{}")
    r = admin.post("/api/admin/storage", json={"backup_dir": str(tmp_path / "dbx" / "نسخ")})
    assert r.status_code == 422 and "السحابة" in r.json()["detail"]
    assert admin.post("/api/admin/storage", json={"data_dir": str(tmp_path / "Marsad")}).status_code == 200


# ---------- I12: ملفات الواجهة ----------

def test_assets_are_immutable_and_precompressed(make_client, tmp_path, monkeypatch):
    import gzip

    from fastapi.testclient import TestClient

    from marsad.main import create_app

    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text('<div id="root"></div><script src="/assets/a-1.js"></script>')
    js = b"console.log('x');" * 200
    (dist / "assets" / "a-1.js").write_bytes(js)
    (dist / "assets" / "a-1.js.gz").write_bytes(gzip.compress(js))
    make_client()  # يهيّئ البيئة
    c = TestClient(create_app(dist))
    r = c.get("/assets/a-1.js", headers={"Accept-Encoding": "gzip"})
    assert r.status_code == 200 and r.headers["content-encoding"] == "gzip" and "immutable" in r.headers["cache-control"]
    assert r.content == js  # العميل يفك الضغط
    r = c.get("/assets/a-1.js", headers={"Accept-Encoding": "identity"})
    assert "content-encoding" not in r.headers and "immutable" in r.headers["cache-control"]
    assert c.get("/some/page").headers["cache-control"] == "no-cache"


# ---------- I6: ورقة الاسترداد ----------

def test_recovery_sheet_needs_password_and_is_audited(admin, monkeypatch):
    monkeypatch.setenv("MARSAD_SECRET_KEY", "s3cr3t-key")
    w = admin.get("/api/admin/system-health").json()["warnings"]
    assert any("ورقة الاسترداد" in x["text"] for x in w)
    assert admin.post("/api/admin/ops/recovery-sheet", json={"password": "خطأ"}).status_code == 403
    r = admin.post("/api/admin/ops/recovery-sheet", json={"password": "correct-horse-1"}).json()
    assert "secret_key=s3cr3t-key" in r["text"] and r["file_name"].endswith(".txt")
    w = admin.get("/api/admin/system-health").json()["warnings"]
    assert not any("ورقة الاسترداد" in x["text"] for x in w)


# ---------- B8: مراحل البدء لغلاف ويندوز ----------

def test_startup_progress_file_written_during_safety_backup(app_env):
    from marsad.core.paths import ensure_storage
    from marsad.ops import startup

    startup.phase("backup", "نسخة أمان…")
    for _ in range(3):
        startup.tick()
    d = json.loads((ensure_storage().logs / "startup.json").read_text(encoding="utf-8"))
    assert d["phase"] == "backup" and d["at"] and d["pid"]
    startup.ready()
    assert json.loads((ensure_storage().logs / "startup.json").read_text(encoding="utf-8"))["phase"] == "ready"


def test_device_profile_and_app_memory(app_env):
    from marsad.core.paths import ensure_storage
    from marsad.ops import device

    p = device.profile(ensure_storage().root)
    assert set(p) == {"ram_total", "disk", "low"}
    m = device.app_memory()
    assert m["bytes"] and m["total"]


def test_ops_status_for_everyone(admin, make_client):
    from tests.conftest import invite_user

    u, _ = invite_user(admin, make_client, "rep@example.com", ["journalist"])
    s = u.get("/api/ops/status").json()
    assert {"offline", "metered", "clock", "version", "newsroom_tz_ar"} <= set(s) and "update_available" not in s


# ---------- I11: رفع الميدان على قطع يُستأنف ----------

def test_field_chunked_upload_resumes_and_seals(admin):
    import io as _io

    from PIL import Image

    cid = admin.post("/api/claims", json={"text": "صورة من مكان الحدث تُتداول اليوم"}).json()["id"]
    b = _io.BytesIO()
    Image.new("RGB", (300, 300), (10, 200, 10)).save(b, "PNG")
    raw = b.getvalue()
    sha = hashlib.sha256(raw).hexdigest()
    up = admin.post("/api/field/upload", json={"size": len(raw), "name": "ميدان.png"}).json()
    uid = up["id"]
    half = len(raw) // 2
    put = lambda off, body: admin.put(f"/api/field/upload/{uid}", content=body,  # noqa: E731
                                      headers={"X-Offset": str(off), "Content-Type": "application/octet-stream"})
    assert put(0, raw[:half]).json()["received"] == half
    assert put(0, raw[:half]).json()["received"] == half  # وصلت مرتين (انقطع الرد): لا تُكتب مرتين
    assert put(half + 5, raw[half:]).status_code == 409
    assert admin.get(f"/api/field/upload/{uid}").json()["received"] == half  # الهاتف يسأل «كم وصل؟»
    assert admin.post(f"/api/field/upload/{uid}/finish", data={"claim_id": str(cid), "device_sha": sha}).status_code == 409  # لم يكتمل
    assert put(half, raw[half:]).json()["received"] == len(raw)
    r = admin.post(f"/api/field/upload/{uid}/finish", data={"claim_id": str(cid), "device_sha": sha, "client_id": "ch-1"})
    assert r.status_code == 200, r.text
    assert r.json()["sealed"] is True
    assert admin.get(f"/api/field/upload/{uid}").status_code == 404
