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
