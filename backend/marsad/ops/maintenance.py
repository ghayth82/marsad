"""الصيانة الليلية التي لا تضيع حين يكون الجهاز مطفأً في الليل.

كانت مهام الليل (لقطة مؤشرات الجهات، تنظيف المؤقت، مطابقة فهرس البحث، تجربة الاسترداد، تذكير طلبات المعلومات)
تعمل بساعة الحائط، والطابور يُسقط النبضة التي تأخرت أكثر من عشر دقائق: حاسوب يُطفأ ليلًا لا تعمل عليه أبدًا.
الآن: نبضة واحدة كل خمس دقائق تشغّل كل مهمة فاتها موعدها الأخير (بتوقيت غرفة الأخبار)، كما تفعل النسخ الاحتياطية،
فتعمل في أول تشغيل بعد الموعد. الثقيلة منها تنتظر عشر دقائق بعد بدء البرنامج حتى لا تبطئ فتحه.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Callable
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

log = logging.getLogger("marsad.maintenance")

LAST_KEY = "maintenance.last"
WARMUP_S = 600
STARTED = time.monotonic()
JOBS_KEEP_HOURS = 48           # المهام التي نجحت: يومان
JOBS_FAILED_KEEP_HOURS = 14 * 24  # التي فشلت: أسبوعان (للتشخيص)


@dataclass(frozen=True)
class Task:
    id: str
    name: str
    at: str           # الموعد المفضّل «HH:MM» بتوقيت غرفة الأخبار
    heavy: bool
    run: Callable[[Session], object]
    every_days: int = 1


def _ratings(db: Session):
    from marsad.api.ratings import daily_snapshots

    return daily_snapshots(db)


def _cleanup(db: Session):
    from marsad.tasks import cleanup_files

    return cleanup_files(db)


def _reconcile(db: Session):
    from marsad import search_health

    return search_health.reconcile(db)


def _drill(db: Session):
    from marsad import backups

    return [backups.restore_drill(db, pid, full=False)["ok"] for pid in backups.drill_due(db)]  # الشهري بعيّنة؛ الكامل بالزر


def _foi(db: Session):
    from marsad.desk.foi import reminders

    out = reminders(db)
    db.commit()
    return out


def _prune(db: Session):
    return prune_jobs(db)


def _update_check(db: Session):
    from marsad.ops import updates

    return updates.check_channel(db) if updates.channel_url(db) else "off"


TASKS: tuple[Task, ...] = (
    Task("foi-reminders", "تذكير طلبات المعلومات", "06:37", False, _foi),
    Task("cleanup-tmp", "تنظيف الملفات المؤقتة وبقايا النسخ", "03:17", False, _cleanup),
    Task("update-check", "التحقق من وجود إصدار جديد", "05:07", False, _update_check),
    Task("ratings-snapshot", "لقطة مؤشرات الجهات", "02:41", True, _ratings),
    Task("prune-jobs", "تنظيف سجل طابور المهام", "03:31", True, _prune),
    Task("search-reconcile", "مطابقة فهرس البحث", "03:47", True, _reconcile),
    Task("restore-drill", "تجربة الاسترداد الشهرية", "04:13", True, _drill),
)
BY_ID = {t.id: t for t in TASKS}


def _tz(db: Session) -> ZoneInfo:
    from marsad.reports.core import schedule

    return ZoneInfo(schedule(db)["tz"])


def last_runs(db: Session) -> dict:
    from marsad.models import SystemSetting

    row = db.get(SystemSetting, LAST_KEY)
    return dict(row.value) if row is not None and isinstance(row.value, dict) else {}


def _save(db: Session, tid: str, rec: dict) -> None:
    from sqlalchemy.orm.attributes import flag_modified

    from marsad.models import SystemSetting

    row = db.get(SystemSetting, LAST_KEY)
    cur = dict(row.value) if row is not None and isinstance(row.value, dict) else {}
    cur[tid] = rec
    if row is None:
        db.add(SystemSetting(key=LAST_KEY, value=cur))
    else:
        row.value = cur
        flag_modified(row, "value")
    db.commit()


def slot(t: Task, now_local: datetime) -> datetime:
    hh, mm = (int(x) for x in t.at.split(":"))
    s = now_local.replace(hour=hh, minute=mm, second=0, microsecond=0)
    return s if s <= now_local else s - timedelta(days=1)


def due(db: Session, now: datetime | None = None, warm: bool | None = None) -> list[Task]:
    """المهام التي فاتها موعدها الأخير. warm=False: البرنامج بدأ قبل أقل من عشر دقائق، فالثقيلة تنتظر."""
    now = now or datetime.now(timezone.utc)
    warm = (time.monotonic() - STARTED >= WARMUP_S) if warm is None else warm
    local = now.astimezone(_tz(db))
    runs = last_runs(db)
    out = []
    for t in TASKS:
        if t.heavy and not warm:
            continue
        last = (runs.get(t.id) or {}).get("at")
        try:
            last_dt = datetime.fromisoformat(last).astimezone(local.tzinfo) if last else None
        except ValueError:
            last_dt = None
        if last_dt is None or last_dt < slot(t, local) - timedelta(days=t.every_days - 1):
            out.append(t)
    return out


def run_due(db: Session, now: datetime | None = None, warm: bool | None = None) -> dict:
    """يشغّل ما فات موعده، واحدة بعد أخرى. عطل مهمة يُسجَّل ولا يوقف غيرها، ولا تُعاد قبل موعدها القادم."""
    out = {}
    for t in due(db, now, warm):
        at = (now or datetime.now(timezone.utc)).isoformat(timespec="seconds")
        try:
            r = t.run(db)
            db.commit()
            rec = {"at": at, "ok": True, "result": r if isinstance(r, (int, str, bool, dict, list)) else str(r)}
        except Exception as e:  # noqa: BLE001 — مهمة صيانة فشلت لا توقف البقية
            db.rollback()
            log.warning("فشلت مهمة الصيانة %s: %s", t.id, e)
            rec = {"at": at, "ok": False, "message": str(e)[:300]}
        _save(db, t.id, rec)
        out[t.id] = rec["ok"]
    return out


def summary(db: Session) -> dict:
    """لـ«صحة النظام»: «آخر صيانة ليلية» وحال كل مهمة."""
    runs = last_runs(db)
    rows = [{"id": t.id, "name": t.name, "at": (runs.get(t.id) or {}).get("at"), "ok": (runs.get(t.id) or {}).get("ok"),
             "message": (runs.get(t.id) or {}).get("message", "")} for t in TASKS]
    done = [r["at"] for r in rows if r["at"]]
    return {"last": max(done) if done else None, "tasks": rows,
            "failed": [r["name"] for r in rows if r["ok"] is False]}


# ---------- سجل الطابور ----------

def prune_jobs(db: Session) -> dict:
    """يحذف من جداول الطابور (PostgreSQL) ما انتهى منذ مدة: الناجحة بعد يومين، والفاشلة والملغاة بعد أسبوعين.
    الأحداث تُحذف معها (ON DELETE CASCADE). SQLite (التطوير): لا طابور في القاعدة."""
    from sqlalchemy import text

    bind = db.get_bind()
    if bind.dialect.name != "postgresql":
        return {"deleted": 0}
    from procrastinate import sql

    q = sql.queries["delete_old_jobs"]
    if not db.scalar(text("SELECT to_regclass('procrastinate_jobs') IS NOT NULL")):
        return {"deleted": 0}
    before = db.scalar(text("SELECT count(*) FROM procrastinate_jobs")) or 0
    db.commit()
    with bind.begin() as conn:
        conn.exec_driver_sql(q, {"statuses": ["succeeded"], "queue": None, "nb_hours": JOBS_KEEP_HOURS})
        conn.exec_driver_sql(q, {"statuses": ["failed", "cancelled", "aborted"], "queue": None, "nb_hours": JOBS_FAILED_KEEP_HOURS})
    after = db.scalar(text("SELECT count(*) FROM procrastinate_jobs")) or 0
    return {"deleted": int(before - after), "left": int(after)}
