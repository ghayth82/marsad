"""الموثوقية والتشغيل (المراجعة الرابعة، 27 ديسمبر): الرجوع على الخادم، ضغط النسخ المشفّرة، كشف الانقطاع،
لقطات التحديث، تأجيل النسخ، السحب على اتصال محدود، وغيرها."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "deploy" / "server" / "marsad"

# ---------------------------------------------------------------- 1. marsad rollback / update (docker وهمي)

FAKE_DOCKER = r"""#!/usr/bin/env bash
# docker وهمي: يسجّل كل أمر مع الصورة المكتوبة في .env لحظتها، وينفّذ ما يلزم من الملفات
img="$(grep -E '^MARSAD_IMAGE=' .env | tail -n1 | cut -d= -f2-)"
echo "IMG=$img :: $*" >> "$FAKE_LOG"
args="$*"
case "$args" in
  *"pg_dump"*) f="$(echo "$args" | sed -n 's#.* -f /backups/\([^ ]*\).*#\1#p')"; mkdir -p "backups/$(dirname "$f")"; echo dump > "backups/$f" ;;
  *"compose run"*) echo full ;;
  "image inspect"*) echo "MARSAD_VERSION=${FAKE_NEW_VERSION:-v2}" ;;
  "compose exec -T api python -c"*) [[ "${FAKE_UNHEALTHY:-}" == "$img" ]] && exit 1 ;;
esac
exit 0
"""


def _server(tmp_path: Path, env: dict[str, str]) -> tuple[Path, Path, dict[str, str]]:
    if not shutil.which("bash") or not shutil.which("realpath"):
        pytest.skip("bash غير متاح")
    d = tmp_path / "srv"
    (d / "backups" / "db").mkdir(parents=True)
    (d / ".env").write_text("".join(f"{k}={v}\n" for k, v in env.items()), encoding="utf-8")
    bindir = tmp_path / "bin"
    bindir.mkdir()
    (bindir / "docker").write_text(FAKE_DOCKER, encoding="utf-8")
    (bindir / "docker").chmod(0o755)
    log = tmp_path / "docker.log"
    run_env = {
        "PATH": f"{bindir}:{os.environ.get('PATH', '/usr/bin:/bin')}",
        "MARSAD_DIR": str(d),
        "FAKE_LOG": str(log),
        "MARSAD_UPDATE_LOG": str(tmp_path / "update.log"),
        "HOME": str(tmp_path),
    }
    return d, log, run_env


def _env(d: Path) -> dict[str, str]:
    out = {}
    for line in (d / ".env").read_text(encoding="utf-8").splitlines():
        k, _, v = line.partition("=")
        out[k] = v
    return out


def test_rollback_stops_new_then_restores_and_recreates_on_old_image(tmp_path):
    pre = tmp_path / "srv" / "backups" / "db" / "pre-update" / "pre-update-v1.dump"
    d, log, env = _server(tmp_path, {"MARSAD_IMAGE": "reg/marsad:v2", "MARSAD_PREVIOUS_IMAGE": "reg/marsad:v1",
                                     "MARSAD_PREVIOUS_BACKUP": str(pre)})
    pre.parent.mkdir(parents=True)
    pre.write_text("old", encoding="utf-8")
    r = subprocess.run(["bash", str(SCRIPT), "rollback"], env={**env, "MARSAD_YES": "1"}, capture_output=True,
                       text=True, cwd=d, timeout=120)
    assert r.returncode == 0, r.stdout + r.stderr
    calls = log.read_text(encoding="utf-8").splitlines()
    i_stop = next(i for i, c in enumerate(calls) if "compose stop api worker" in c)
    i_restore = next(i for i, c in enumerate(calls) if "pg_restore" in c)
    i_up = next(i for i, c in enumerate(calls) if "up -d --force-recreate api worker" in c)
    # الإصدار الجديد يُوقف قبل تبديل الصورة، والاستعادة من نسخة ما قبل التحديث، ثم حاويات جديدة بالصورة القديمة
    assert "IMG=reg/marsad:v2" in calls[i_stop]
    assert i_stop < i_restore < i_up
    assert "/backups/db/pre-update/pre-update-v1.dump" in calls[i_restore]
    assert "IMG=reg/marsad:v1" in calls[i_up]
    # لا «compose start» (يعيد الحاويات القديمة بصورة الإصدار الجديد فيرقّي القاعدة المستعادة)
    assert not any(":: compose start" in c for c in calls)
    e = _env(d)
    assert e["MARSAD_IMAGE"] == "reg/marsad:v1" and e["MARSAD_PREVIOUS_IMAGE"] == "reg/marsad:v2"


def test_rollback_refuses_without_pre_update_backup(tmp_path):
    d, log, env = _server(tmp_path, {"MARSAD_IMAGE": "reg/marsad:v2", "MARSAD_PREVIOUS_IMAGE": "reg/marsad:v1",
                                     "MARSAD_PREVIOUS_BACKUP": "/nowhere/gone.dump"})
    r = subprocess.run(["bash", str(SCRIPT), "rollback"], env={**env, "MARSAD_YES": "1"}, capture_output=True,
                       text=True, cwd=d, timeout=60)
    assert r.returncode != 0
    assert "لا أستطيع الرجوع" in r.stderr
    assert _env(d)["MARSAD_IMAGE"] == "reg/marsad:v2"  # لم تُبدَّل الصورة
    assert not log.exists() or "compose stop" not in log.read_text(encoding="utf-8")


def test_rollback_without_previous_image_says_so(tmp_path):
    d, _log, env = _server(tmp_path, {"MARSAD_IMAGE": "reg/marsad:v2"})
    r = subprocess.run(["bash", str(SCRIPT), "rollback"], env={**env, "MARSAD_YES": "1"}, capture_output=True,
                       text=True, cwd=d, timeout=60)
    assert r.returncode != 0 and "لا إصدار سابق مسجّل" in r.stdout


def test_update_keeps_pre_update_dump_outside_rotation(tmp_path):
    d, log, env = _server(tmp_path, {"MARSAD_IMAGE": "reg/marsad:v1", "MARSAD_CHANNEL": "latest"})
    old = d / "backups" / "db" / "pre-update" / "pre-update-v0.dump"
    old.parent.mkdir(parents=True)
    old.write_text("older", encoding="utf-8")
    r = subprocess.run(["bash", str(SCRIPT), "update"], env={**env, "FAKE_NEW_VERSION": "v2"}, capture_output=True,
                       text=True, cwd=d, timeout=120)
    assert r.returncode == 0, r.stdout + r.stderr
    e = _env(d)
    assert e["MARSAD_IMAGE"] == "reg/marsad:v2" and e["MARSAD_PREVIOUS_IMAGE"] == "reg/marsad:v1"
    pre = Path(e["MARSAD_PREVIOUS_BACKUP"])
    assert pre.parent.name == "pre-update" and pre.is_file() and pre.name == "pre-update-v1.dump"
    assert not old.exists()  # نسخة ما قبل تحديث أقدم تُحذف بعد التحديث الناجح التالي
    assert "pull -q reg/marsad:latest" in log.read_text(encoding="utf-8")
    # دورة النسخ اليومية (آخر 14 في backups/db/*.dump) لا ترى مجلد pre-update
    for i in range(16):
        (d / "backups" / "db" / f"marsad-2026010{i:02d}.dump").write_text("x", encoding="utf-8")
    subprocess.run(["bash", str(SCRIPT), "backup"], env=env, capture_output=True, text=True, cwd=d, timeout=120)
    assert pre.is_file()


def test_update_failure_rolls_back_to_old_image(tmp_path):
    d, log, env = _server(tmp_path, {"MARSAD_IMAGE": "reg/marsad:v1", "MARSAD_CHANNEL": "latest"})
    r = subprocess.run(["bash", str(SCRIPT), "update"],
                       env={**env, "FAKE_NEW_VERSION": "v2", "FAKE_UNHEALTHY": "reg/marsad:v2", "MARSAD_UPDATE_WAIT": "1"},
                       capture_output=True, text=True, cwd=d, timeout=200)
    # healthy 900 ينتظر طويلًا: يُختصر بمتغير
    assert r.returncode != 0
    assert _env(d)["MARSAD_IMAGE"] == "reg/marsad:v1"
    calls = log.read_text(encoding="utf-8").splitlines()
    assert any("IMG=reg/marsad:v1" in c and "force-recreate" in c for c in calls)


def test_update_default_channel_is_stable_with_fallback(tmp_path):
    d, log, env = _server(tmp_path, {"MARSAD_IMAGE": "reg/marsad:v1"})
    fake = (tmp_path / "bin" / "docker").read_text(encoding="utf-8")
    fake = fake.replace('case "$args" in', 'case "$args" in\n  "pull -q reg/marsad:stable") echo "manifest unknown" >&2; exit 1 ;;')
    (tmp_path / "bin" / "docker").write_text(fake, encoding="utf-8")
    r = subprocess.run(["bash", str(SCRIPT), "update"], env={**env, "FAKE_NEW_VERSION": "v1"}, capture_output=True,
                       text=True, cwd=d, timeout=120)
    assert r.returncode == 0, r.stdout + r.stderr
    text = log.read_text(encoding="utf-8")
    assert "pull -q reg/marsad:stable" in text and "pull -q reg/marsad:latest" in text
    assert "لم يُنشر إصدار مستقر" in r.stdout


# ---------------------------------------------------------------- 2. النسخة المشفّرة تُضغط قبل التشفير


def test_seal_compresses_before_encrypting_and_reads_old_format():
    import io

    from marsad.transfer import MAGIC, _Seal

    seal = _Seal(b"k" * 32)
    body = ("سطر جدول متكرر في النسخة " * 20000).encode()
    buf = io.BytesIO()
    seal.write_stream(buf, "tables/x/00000.jsonl", body)
    assert len(buf.getvalue()) < len(body) / 5  # كان المشفّر بحجم النص كاملًا
    buf.seek(0)
    assert b"".join(seal.read_stream(buf, "tables/x/00000.jsonl")) == body

    # الصيغة 2 القديمة (دون ضغط) تبقى مقروءة
    prefix = os.urandom(8)
    old = io.BytesIO()
    old.write(MAGIC + prefix)
    ct = seal.aead.encrypt(prefix + (0).to_bytes(4, "big"), b"old body", b"m|last")
    old.write(len(ct).to_bytes(4, "big") + ct)
    old.seek(0)
    assert b"".join(seal.read_stream(old, "m")) == b"old body"

    # ما لا يصغر بالضغط (صورة، فيديو) يُخزَّن كما هو داخل القطعة
    rnd = os.urandom(300_000)
    buf = io.BytesIO()
    seal.write_stream(buf, "b", rnd)
    assert len(buf.getvalue()) < len(rnd) + 200
    buf.seek(0)
    assert b"".join(seal.read_stream(buf, "b")) == rnd


def _pkg(admin, dest, **kw):
    body = {"name": "أسبوعي", "items": ["db:claims"], "dest": str(dest),
            "schedule": {"kind": "manual"}, "keep": 3, "encrypt": False, **kw}
    r = admin.post("/api/admin/backup/packages", json=body)
    assert r.status_code == 200, r.text
    return r.json()


def test_encrypted_package_is_close_to_unencrypted_size(admin, tmp_path):
    for i in range(60):
        assert admin.post("/api/claims", json={"text": f"شائعة رقم {i} عن انقطاع الكهرباء في المدينة " * 3,
                                               "speaker": ""}).status_code == 200
    plain_dest, enc_dest = tmp_path / "a", tmp_path / "b"
    plain_dest.mkdir()
    enc_dest.mkdir()
    p1 = _pkg(admin, plain_dest, name="عادية")
    p2 = _pkg(admin, enc_dest, name="مشفّرة", encrypt=True, passphrase="correct horse 9")
    for p in (p1, p2):
        assert admin.post(f"/api/admin/backup/packages/{p['id']}/run").status_code == 200
    size = lambda d: sum(f.stat().st_size for f in d.rglob("*.marsad-backup"))  # noqa: E731
    assert size(enc_dest) <= size(plain_dest) * 1.2 + 4096, (size(enc_dest), size(plain_dest))
    path = admin.post("/api/admin/backup/list", json={"folder": str(next(enc_dest.rglob("*.marsad-backup")).parent)}).json()[0]["path"]
    r = admin.post("/api/admin/backup/inspect", json={"path": path, "passphrase": "correct horse 9"})
    assert r.status_code == 200, r.text
    assert next(c for c in r.json()["contents"] if c["id"] == "db:claims")["rows"] >= 60
    # المحتوى المضغوط ثم المشفّر يُفك ويُسترد
    r = admin.post("/api/admin/backup/restore", json={"path": path, "items": ["db:claims"], "passphrase": "correct horse 9"})
    assert r.status_code == 200, r.text


# ---------------------------------------------------------------- 7. الملفات التي تعذّر نسخها تُعدّ وتُذكر، والمسار لا يطول


def _db():
    from marsad.db import get_db

    return next(get_db())


def test_skipped_files_are_counted_and_warned(admin, tmp_path, monkeypatch):
    import shutil as sh

    from sqlalchemy import select

    from marsad import backups
    from marsad.core.paths import ensure_storage
    from marsad.models.engines import Notification

    d = ensure_storage().cases / "عقود"
    d.mkdir(parents=True, exist_ok=True)
    (d / "وثيقة - أ - aaaaaaaa - 2026-12-27.pdf").write_bytes(b"%PDF a")
    (d / "وثيقة - ب - bbbbbbbb - 2026-12-27.pdf").write_bytes(b"%PDF b")
    real = sh.copy2

    def locked(src, dst, *a, **k):
        if "ب - bbbb" in str(src):
            raise PermissionError(13, "الملف مقفل")
        return real(src, dst, *a, **k)

    monkeypatch.setattr(backups.shutil, "copy2", locked)
    db = _db()
    pkg = backups.upsert(db, {"name": "ملفات", "items": ["files:cases"], "dest": str(tmp_path), "schedule": {"kind": "manual"},
                              "keep": 3, "encrypt": False}, None)
    db.commit()
    r = backups.run_package(db, pkg["id"])
    assert r["ok"] and r["skipped"] == 1 and r["files"] == 1
    p = next(x for x in backups.packages(db) if x["id"] == pkg["id"])
    assert p["last_skipped"] == 1 and "وتعذّر" in p["last_message"]
    assert any(n.kind == "backup.failed" and "تعذّر نسخ" in n.text for n in db.scalars(select(Notification)))
    assert any(w["kind"] == "skipped_files" for w in backups.warnings(db)) is False  # باقة يدوية: لا تنبيه في الصفحة
    rows = [dict(x, schedule={"kind": "daily", "time": "03:00"}) if x["id"] == pkg["id"] else x for x in backups.packages(db)]
    backups._save(db, rows)
    db.commit()
    assert any(w["kind"] == "skipped_files" for w in backups.warnings(db))
    # نسخة تالية ناجحة كلها تمسح العدّاد
    monkeypatch.setattr(backups.shutil, "copy2", real)
    assert backups.run_package(db, pkg["id"])["skipped"] == 0
    p = next(x for x in backups.packages(db) if x["id"] == pkg["id"])
    assert p["last_skipped"] == 0
    db.close()


def test_relative_path_is_capped(admin):
    from marsad.core import naming

    name = naming.file_name("موقع إخباري طويل الاسم جدًا جدًا", "عنوان " * 30, "abcdef1234", None, ".html.gz")
    rel, path = naming.place("monitor", "2026-12", "مصدر باسم طويل " * 8, name=name)
    assert len(rel) <= naming.REL_MAX, (len(rel), rel)
    assert rel.endswith(".html.gz") and "abcdef12" in rel and naming.today() in rel
    short = naming.file_name("خبرني", "تأجيل الامتحانات", "ab12cd34ef", None, ".pdf")
    assert naming.place("monitor", "2026-12", name=short)[0].endswith(short)  # الاسم القصير كما هو


# ---------------------------------------------------------------- 8. النسخ المجدولة تنتظر هدوء الجهاز، والفشل يتباعد


def test_scheduled_backup_waits_for_warmup_and_quiet(monkeypatch):
    from marsad import backups
    from marsad.ops import activity, maintenance

    monkeypatch.setattr(maintenance, "STARTED", 1000.0)
    monkeypatch.setitem(backups._DEFER, "since", None)
    assert backups.quiet_enough(1000.0 + 60) == (False, "warmup")
    activity.touch("/api/claims", now=1000.0 + 700)
    assert backups.quiet_enough(1000.0 + 710) == (False, "busy")
    assert backups.quiet_enough(1000.0 + 700 + backups.QUIET_S + 1)[0] is True
    # الصحفي يعمل باستمرار: تبدأ بعد نصف ساعة على كل حال
    monkeypatch.setitem(backups._DEFER, "since", None)
    t = 5000.0
    activity.touch("/api/items", now=t)
    assert backups.quiet_enough(t + 1)[0] is False
    activity.touch("/api/items", now=t + backups.MAX_DEFER_S)
    assert backups.quiet_enough(t + backups.MAX_DEFER_S + 1) == (True, "deferred_max")
    # استطلاع الواجهة الدوري لا يُعدّ نشاطًا
    before = activity._LAST["at"]
    activity.touch("/api/me/notifications")
    activity.touch("/api/presence")
    assert activity._LAST["at"] == before


def test_run_due_respects_quiet(admin, tmp_path, monkeypatch):
    from marsad import backups

    db = _db()
    pkg = backups.upsert(db, {"name": "مجدولة", "items": ["db:accounts"], "dest": str(tmp_path),
                              "schedule": {"kind": "daily", "time": "00:00"}, "keep": 3, "encrypt": False}, None)
    db.commit()
    assert pkg["id"] in backups.due(db)
    monkeypatch.setattr(backups, "quiet_enough", lambda: (False, "warmup"))
    assert backups.run_due(db) == []
    assert backups.run_due(db, quiet=True)
    db.close()


def test_backup_failures_back_off():
    from marsad.backups import retry_minutes

    assert [retry_minutes({"fail_count": n}) for n in (1, 2, 3, 4, 9)] == [5, 15, 60, 60, 60]
    assert retry_minutes({}) == 5


def test_retry_waits_longer_after_second_failure(admin, tmp_path, monkeypatch):
    from datetime import datetime, timedelta, timezone

    from marsad import backups

    db = _db()
    pkg = backups.upsert(db, {"name": "تفشل", "items": ["db:accounts"], "dest": str(tmp_path),
                              "schedule": {"kind": "daily", "time": "00:00"}, "keep": 3, "encrypt": False}, None)
    db.commit()
    monkeypatch.setattr(backups, "create_backup", lambda *a, **k: (_ for _ in ()).throw(backups.BackupError("القرص ممتلئ")))
    backups.run_package(db, pkg["id"])
    backups.run_package(db, pkg["id"])
    p = next(x for x in backups.packages(db) if x["id"] == pkg["id"])
    assert p["fail_count"] == 2
    now = datetime.now(timezone.utc)
    assert pkg["id"] not in backups.due(db, now + timedelta(minutes=6))
    assert pkg["id"] in backups.due(db, now + timedelta(minutes=16))
    db.close()


def test_monthly_drill_restores_a_sample_and_checks_files(admin, tmp_path, monkeypatch):
    from marsad import backups
    from marsad.core.paths import ensure_storage

    for i in range(30):
        admin.post("/api/claims", json={"text": f"شائعة العيّنة رقم {i} عن المدارس", "speaker": ""})
    d = ensure_storage().cases / "عيّنة"
    d.mkdir(parents=True, exist_ok=True)
    (d / "وثيقة - ج - cccccccc - 2026-12-27.pdf").write_bytes(b"%PDF c" * 100)
    db = _db()
    pkg = backups.upsert(db, {"name": "للاختبار", "items": ["db:claims", "files:cases"], "dest": str(tmp_path),
                              "schedule": {"kind": "daily", "time": "00:00"}, "keep": 3, "encrypt": True,
                              "passphrase": "correct horse 9"}, None)
    db.commit()
    assert backups.run_package(db, pkg["id"])["ok"]
    monkeypatch.setattr(backups, "DRILL_SAMPLE_ROWS", 5)
    r = backups.restore_drill(db, pkg["id"], full=False)
    assert r["ok"], r
    assert "بعيّنة" in r["message"]
    # ملف نُزع من المخزن يُكشف
    store = next(tmp_path.rglob(backups.STORE_NAME))
    for f in store.rglob("*"):
        if f.is_file() and f.suffix != ".json":
            f.unlink()
    r = backups.restore_drill(db, pkg["id"], full=True)
    assert not r["ok"] and any("ملف ناقص" in x for x in r["problems"])
    db.close()


# ---------------------------------------------------------------- 14. الخادم: نسخة البرنامج الكاملة أسبوعية


def test_server_app_package_becomes_weekly(admin, monkeypatch):
    from marsad import backups
    from marsad.config import get_settings

    db = _db()
    monkeypatch.setattr(get_settings(), "mode", "server")
    rows = [dict(r, server_weekly=False, schedule={"kind": "daily", "time": "03:23", "weekday": 4, "day": 1}, keep=14)
            if r["id"] == backups.DAILY_ID else r for r in backups.packages(db)]
    backups._save(db, rows)
    db.commit()
    backups.ensure_daily(db)
    d = next(r for r in backups.packages(db) if r["id"] == backups.DAILY_ID)
    assert d["schedule"]["kind"] == "weekly" and d["keep"] == 4 and d["server_weekly"]
    # ما غيّره المدير بيده يبقى
    rows = [dict(r, server_weekly=False, schedule={"kind": "daily", "time": "01:00"}, keep=7) if r["id"] == backups.DAILY_ID else r
            for r in backups.packages(db)]
    backups._save(db, rows)
    db.commit()
    backups.ensure_daily(db)
    d = next(r for r in backups.packages(db) if r["id"] == backups.DAILY_ID)
    assert d["schedule"]["kind"] == "daily" and d["keep"] == 7
    db.close()


# ---------------------------------------------------------------- 18. رسالة تغيّر المفتاح في سياق النسخ


def test_changed_master_key_message_is_about_backups(admin, tmp_path):
    from marsad import backups

    db = _db()
    pkg = backups.upsert(db, {"name": "مفتاح", "items": ["db:accounts"], "dest": str(tmp_path), "schedule": {"kind": "manual"},
                              "keep": 3, "encrypt": True, "passphrase": "correct horse 9"}, None)
    db.commit()
    rows = [dict(r, passphrase_enc="gAAAAA-not-valid") if r["id"] == pkg["id"] else r for r in backups.packages(db)]
    backups._save(db, rows)
    db.commit()
    r = backups.run_package(db, pkg["id"])
    assert not r["ok"] and "ورقة الاسترداد" in r["error"] and "المحرك" not in r["error"]
    db.close()


# ---------------------------------------------------------------- 9. وكيل يصل والإنترنت منقطع: المصادر نفسها تكشفه


def _sources(db, n):
    from marsad.models.monitoring import Outlet, Source

    o = Outlet(name="جهة الانقطاع")
    db.add(o)
    db.flush()
    out = []
    for i in range(n):
        s = Source(outlet_id=o.id, url=f"https://net{i}.example/feed", kind="rss", read_url=f"https://net{i}.example/feed")
        db.add(s)
        out.append(s)
    db.commit()
    return out


def test_reachable_proxy_does_not_hide_offline(admin, monkeypatch):
    from datetime import datetime, timedelta, timezone

    from sqlalchemy import select

    from marsad.models.engines import Notification
    from marsad.monitor import fetch, readers
    from marsad.monitor.service import check_source
    from marsad.ops import netstate

    netstate.reset_checks()
    monkeypatch.setitem(readers.READERS, "rss", lambda u, m: (_ for _ in ()).throw(fetch.FetchError.of("dns", "getaddrinfo failed")))
    monkeypatch.setattr(netstate, "PROBE", lambda: True)  # الوكيل يصل
    db = _db()
    srcs = _sources(db, 8)
    for _ in range(3):
        for s in srcs:
            check_source(db, s)
        db.commit()
    kinds = [n.kind for n in db.scalars(select(Notification))]
    assert "device.offline" in kinds
    assert all(s.status != "error" for s in srcs), [s.consecutive_errors for s in srcs]
    st = netstate.state(db)
    assert st["offline_since"] and st["reason"] == "sources"
    # عند الموعد: الوكيل ما زال يصل ⇐ «probe» (بضعة مصادر تُجرَّب)، لا «عاد الاتصال»
    now = datetime.now(timezone.utc)
    assert netstate.tick(db, now + timedelta(minutes=2)) == "probe"
    assert netstate.is_offline(db)
    # مصدر نجح: عاد الاتصال، تنبيه واحد
    monkeypatch.setitem(readers.READERS, "rss", lambda u, m: ([], {}))
    check_source(db, srcs[0])
    db.commit()
    assert not netstate.is_offline(db)
    assert len([n for n in db.scalars(select(Notification)) if n.kind == "device.online"]) == 1
    netstate.reset_checks()
    db.close()


def test_one_site_down_is_not_offline():
    from marsad.ops import netstate

    netstate.reset_checks()
    for i in range(10):
        netstate.note_check("https://one.example/feed", False, now_mono=100.0 + i)
    assert not netstate.sources_say_offline(110.0)  # موقع واحد، لا خمسة
    for i in range(5):
        netstate.note_check(f"https://h{i}.example/", False, now_mono=111.0)
    for i in range(10):
        netstate.note_check(f"https://ok{i}.example/", True, now_mono=111.0)
    assert not netstate.sources_say_offline(112.0)  # أغلب الفحوص ناجحة
    netstate.reset_checks()
    for i in range(6):
        netstate.note_check(f"https://h{i}.example/", False, now_mono=200.0)
    assert netstate.sources_say_offline(201.0)
    assert not netstate.sources_say_offline(200.0 + netstate.SOURCES_WINDOW_S + 5)  # خارج النافذة
    netstate.reset_checks()


def test_source_error_notifications_are_grouped(admin, monkeypatch):
    from sqlalchemy import select

    from marsad.models.engines import Notification
    from marsad.monitor import fetch, readers
    from marsad.monitor.service import check_source
    from marsad.ops import netstate

    netstate.reset_checks()
    # خطأ من الموقع نفسه (لا شبكة): يُعدّ عطلًا في كل مصدر
    monkeypatch.setitem(readers.READERS, "rss", lambda u, m: (_ for _ in ()).throw(fetch.FetchError("الموقع ردّ 500", status=500)))
    db = _db()
    for n in db.scalars(select(Notification).where(Notification.kind.in_(["source.error", "source.errors"]))):
        db.delete(n)
    db.commit()
    try:
        srcs = _sources(db, 7)
        for _ in range(3):
            for s in srcs:
                check_source(db, s)
            db.commit()
        single = [n for n in db.scalars(select(Notification).where(Notification.kind == "source.error"))]
        group = [n for n in db.scalars(select(Notification).where(Notification.kind == "source.errors"))]
        assert len(single) == 3 and len(group) == 1
        assert "تعذّر رصد 7 مصادر" in group[0].text
    finally:
        db.close()


# ---------------------------------------------------------------- 10. الإعداد يُكتب بلا سباق


def test_settings_upsert_inserts_updates_and_refreshes_session(admin):
    from marsad.core.settings_upsert import upsert
    from marsad.models import SystemSetting

    a, b = _db(), _db()
    assert a.get(SystemSetting, "q5.race") is None
    upsert(a, "q5.race", {"n": 1})
    a.commit()
    upsert(b, "q5.race", {"n": 2})  # «الثاني» لا يجد المفتاح مكررًا
    b.commit()
    row = a.get(SystemSetting, "q5.race")
    a.expire_all()
    assert a.get(SystemSetting, "q5.race").value == {"n": 2} and row is not None
    upsert(a, "q5.race", {"n": 3})
    assert a.get(SystemSetting, "q5.race").value == {"n": 3}  # الكائن المحمَّل يُحدَّث في الجلسة نفسها
    a.commit()
    a.close()
    b.close()


def test_device_offline_rolls_back_failed_session(admin, monkeypatch):
    from marsad.monitor import fetch
    from marsad.monitor.service import _device_offline
    from marsad.ops import netstate

    def boom(db, now):
        raise RuntimeError("UniqueViolation")

    monkeypatch.setattr(netstate, "confirm_offline", boom)
    db = _db()
    called = []
    monkeypatch.setattr(db, "rollback", lambda: called.append(1))
    assert _device_offline(db, fetch.FetchError.of("dns", "x"), None, "https://a.example/") is False
    assert called
    db.close()


# ---------------------------------------------------------------- 15. السحب من الخادم على اتصال محدود


def test_offsite_pull_postponed_on_metered(admin, monkeypatch):
    from marsad import crypto
    from marsad.ops import netstate, offsite

    db = _db()
    offsite._put(db, offsite.PULL_KEY, {"url": "https://srv.example", "token_enc": crypto.encrypt("t")})
    db.commit()
    monkeypatch.setattr(netstate, "metered", lambda db: True)
    called = []
    monkeypatch.setattr(offsite, "pull", lambda db, progress=None: called.append(1))
    assert offsite.run_due(db) == {"ok": False, "postponed": "metered"}
    assert not called
    assert "اتصال محدود" in offsite.public(db)["postponed"]
    monkeypatch.setattr(netstate, "metered", lambda db: False)
    offsite.run_due(db)
    assert called
    db.close()


# ---------------------------------------------------------------- 3. llama-server: لا يبقى بعد الخروج، ويُفرَّغ بعد ربع ساعة


def test_llama_pidfile_reaps_stale_process_from_previous_run(admin, monkeypatch):
    import sys

    from marsad.engines import procs

    p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    try:
        procs.register(p.pid, "chat")
        v = procs._read()
        v[str(p.pid)]["owner"] = -1  # من تشغيل سابق
        procs._write(v)
        psutil = pytest.importorskip("psutil")
        monkeypatch.setattr(psutil.Process, "name", lambda self: "llama-server.exe")
        assert procs.reap_stale() == 1
        p.wait(10)
        assert p.returncode is not None
        assert procs._read() == {}
    finally:
        if p.poll() is None:
            p.kill()


def test_llama_idle_unload_and_low_spec_context(monkeypatch):
    import threading
    import time as _t

    from marsad.engines import procs

    class P:
        def __init__(self):
            self.alive = True

        def poll(self):
            return None if self.alive else 0

    class R:
        def __init__(self):
            self.proc, self.lock, self.last_used, self.stopped = P(), threading.Lock(), _t.monotonic(), 0

        def stop(self):
            self.stopped += 1
            self.proc = None

    r = R()
    reaper = procs.IdleReaper(r)
    monkeypatch.setenv("MARSAD_LLAMA_IDLE_MIN", "15")
    assert reaper.check(_t.monotonic() + 60) is False
    assert reaper.check(_t.monotonic() + 16 * 60) is True and r.stopped == 1
    monkeypatch.setenv("MARSAD_LLAMA_IDLE_MIN", "0")
    r.proc = P()
    assert reaper.check(_t.monotonic() + 10**6) is False  # الصفر يوقف التفريغ
    monkeypatch.setenv("MARSAD_LOW_SPEC", "1")
    assert procs.context_cap() == 8192
    monkeypatch.delenv("MARSAD_LOW_SPEC")
    assert procs.context_cap() == 16384


# ---------------------------------------------------------------- 5. نسخ القاعدة من التحديثات تُعدّ وتُفرَّغ


def test_snapshot_name_matches_desktop_wrapper():
    from marsad.transfer import snapshot_name, snapshots

    assert snapshot_name("9.0.0-rc1") == "marsad_pre_9_0_0_rc1"  # ops.rs: db_snapshot_name

    class E:
        class dialect:
            name = "sqlite"

    assert snapshots(E()) == []


def test_ops_shows_snapshots_and_prune_is_audited(admin, monkeypatch):
    from marsad import transfer

    monkeypatch.setattr(transfer, "snapshots", lambda eng: [{"name": "marsad_pre_1_0", "bytes": 10, "rollback_point": True},
                                                             {"name": "marsad_pre_0_9", "bytes": 20, "rollback_point": False}])
    monkeypatch.setattr(transfer, "drop_snapshots", lambda eng: {"dropped": ["marsad_pre_0_9"], "freed": 20})
    o = admin.get("/api/admin/ops").json()
    assert len(o["device"]["snapshots"]) == 2 and "startup_s" in o["device"]
    r = admin.post("/api/admin/ops/snapshots/prune")
    assert r.status_code == 200 and r.json()["dropped"] == ["marsad_pre_0_9"]
    from sqlalchemy import select

    from marsad.models import AuditLog

    db = _db()
    assert db.scalar(select(AuditLog).where(AuditLog.action == "storage.snapshots_pruned")) is not None
    db.close()


def test_health_warns_about_snapshots_on_full_disk():
    from marsad.health import warnings

    w = warnings({"db_bytes": 100, "snapshots_bytes": 300, "worker_age_s": 1,
                  "snapshots": [{"name": "marsad_pre_1", "bytes": 300, "rollback_point": False}],
                  "disks": [{"label": "البيانات", "free": 200}]})
    assert any("التحديثات السابقة" in x["text"] for x in w)


# ---------------------------------------------------------------- 17. مدة البدء تظهر في «صحة النظام»


def test_startup_duration_recorded(tmp_path, monkeypatch):
    from marsad.ops import startup

    monkeypatch.setattr(startup, "_path", lambda: tmp_path / "startup.json")
    startup.ready()
    assert startup.LAST["startup_s"] is not None and startup.LAST["startup_s"] >= 0
    import json

    assert json.loads((tmp_path / "startup.json").read_text(encoding="utf-8"))["phase"] == "ready"


# ---------------------------------------------------------------- 16. البحث العام دون Meilisearch، والجهات بالطلب، وضغط الردود


def test_search_all_marks_slow_section_and_still_answers(admin, monkeypatch):
    from marsad.api import search_all

    admin.post("/api/claims", json={"text": "شائعة عن الحكومة والمدارس", "speaker": ""})
    real = search_all._capped

    def capped(db, fn, *a, **k):
        if fn is search_all._entities:
            return None  # كأن القسم تجاوز حده الزمني
        return real(db, fn, *a, **k)

    monkeypatch.setattr(search_all, "_capped", capped)
    r = admin.get("/api/search/all", params={"q": "الحكومة"}).json()
    assert r["slow"] == ["أشخاص وجهات"] and "أبطأ من المعتاد" in r["slow_text"]
    assert any(g["key"] == "claims" for g in r["groups"])


def test_outlets_filter_matches_source_url_and_website(admin):
    from marsad.models.monitoring import Outlet, Source

    db = _db()
    o = Outlet(name="جهة الفلترة", website="https://filter-site.example", tags=["رسمي"])
    db.add(o)
    db.flush()
    db.add(Source(outlet_id=o.id, url="https://feeds.filter-feed.example/rss", kind="rss", title="خلاصة الأخبار العاجلة"))
    db.commit()
    db.close()
    for q in ("filter-feed", "filter-site", "العاجلة", "رسمي", "الفلترة"):
        r = admin.get("/api/outlets", params={"envelope": 1, "limit": 50, "q": q}).json()
        assert any(x["name"] == "جهة الفلترة" for x in r["outlets"]), q


def test_api_json_is_gzipped_on_desktop(admin):
    for i in range(5):
        admin.post("/api/claims", json={"text": f"شائعة طويلة للضغط رقم {i} " * 20, "speaker": ""})
    r = admin.get("/api/claims", params={"limit": 50}, headers={"Accept-Encoding": "gzip"})
    assert r.status_code == 200 and r.headers.get("content-encoding") == "gzip"
    from marsad.core.security_mw import ApiGZip

    assert any(s in "/api/admin/backup/file" for s in ApiGZip.SKIP)
