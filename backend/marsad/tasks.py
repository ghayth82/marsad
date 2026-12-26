"""طابور المهام والمجدول داخل PostgreSQL (Procrastinate)، دون Redis.

- على الجهاز: العامل يعمل داخل عملية الخادم نفسها (MARSAD_EMBEDDED_WORKER=1)، فلا عملية إضافية.
- على الخادم: عامل مستقل `python -m marsad.worker`، ويمكن تشغيل أكثر من واحد.
- مع SQLite (التطوير والاختبار فقط): طابور في الذاكرة.

كل قسم يضيف مهامه هنا (أو في blueprint خاص به يُضاف في build_app).
"""

from __future__ import annotations

import time
from datetime import datetime, timezone

import procrastinate
from sqlalchemy import text
from sqlalchemy.engine import Engine

from marsad.config import get_settings

bp = procrastinate.Blueprint()
# طوابير العامل (worker.pools): الدقيقة لا تنتظر الثقيلة
QUEUE_FAST = "fast"        # النبضة والتنبيهات
QUEUE_MONITOR = "monitor"  # فحص المصادر
QUEUE_HEAVY = "system"     # النسخ والتقييم والحملات والمرصد والإحصاءات (الاسم القديم: ما في الطابور يُنفَّذ)


def conninfo(url: str) -> str:
    return url.replace("postgresql+psycopg://", "postgresql://", 1)


def build_app(url: str | None = None) -> procrastinate.App:
    url = url if url is not None else get_settings().database_url
    if url and url.startswith("postgresql"):
        connector = procrastinate.PsycopgConnector(conninfo=conninfo(url))
    else:
        from procrastinate.testing import InMemoryConnector

        connector = InMemoryConnector()
    app = procrastinate.App(connector=connector)
    app.add_tasks_from(bp, namespace="")
    return app


def ensure_queue_schema(engine: Engine) -> bool:
    """ينشئ جداول الطابور في PostgreSQL إن لم تكن موجودة. يعيد True إن أنشأها."""
    if engine.dialect.name != "postgresql":
        return False
    with engine.begin() as conn:
        if conn.execute(text("SELECT to_regclass('procrastinate_jobs')")).scalar():
            return False
        # تنفيذ مباشر دون معاملات: نص المخطط فيه علامات % ليست متغيرات
        with conn.connection.dbapi_connection.cursor() as cur:
            cur.execute(procrastinate.schema.SchemaManager.get_schema())
    return True


# ---------- مهام النظام ----------

HEARTBEAT_KEY = "worker.heartbeat"


@bp.periodic(cron="* * * * *", periodic_id="heartbeat")
@bp.task(name="system.heartbeat", queue=QUEUE_FAST)
def heartbeat(timestamp: int) -> str:
    """نبضة كل دقيقة: تُظهر في لوحة النظام أن العامل يعمل."""
    from marsad.core.settings_upsert import upsert
    from marsad.db import get_db

    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    db = next(get_db())
    try:
        upsert(db, HEARTBEAT_KEY, now)  # الخادم والعامل معًا: جملة واحدة لا تتسابق
        db.commit()
        from marsad.ops import netstate

        try:  # عدّاد استهلاك البيانات وفرق ساعة الجهاز
            netstate.flush_usage(db)
            netstate.save_clock(db)
            db.commit()
        except Exception:  # noqa: BLE001 — العدّاد لا يوقف النبضة
            db.rollback()
    finally:
        db.close()
    return now


@bp.task(name="storage.cleanup_tmp", queue="system")
def cleanup_tmp(timestamp: int, max_age_hours: int = 24) -> int:
    """يمسح ملفات البرنامج المؤقتة القديمة في مجلد tmp فقط (تشغّله الصيانة الليلية: marsad.ops.maintenance)."""
    return cleanup_files(None, max_age_hours)


def cleanup_files(db_=None, max_age_hours: int = 24) -> int:
    from marsad.core.paths import ensure_storage

    tmp = ensure_storage().tmp
    cutoff = time.time() - max_age_hours * 3600
    removed = 0
    for f in tmp.rglob("*"):
        if f.is_file() and f.stat().st_mtime < cutoff:
            f.unlink(missing_ok=True)
            removed += 1
    from marsad import backups
    from marsad.core import jobs
    from marsad.db import get_db

    db = next(get_db())
    try:  # سجلات المهام القديمة، وبقايا نسخ انقطعت
        jobs.recover(db)
        removed += backups.clean_parts(db)
    finally:
        db.close()
    return removed


# ---------- الرصد ----------

@bp.periodic(cron="* * * * *", periodic_id="monitor-tick")
@bp.task(name="monitor.tick", queue="monitor")
def monitor_tick(timestamp: int) -> int:
    """كل دقيقة: يجدول فحص المصادر التي حان موعدها (كل مصدر بتواتره)."""
    from marsad.db import get_db
    from marsad.monitor.service import due_sources

    from marsad.ops import netstate

    db = next(get_db())
    try:
        net = netstate.tick(db)
        if net == "offline":
            db.commit()
            return 0  # الجهاز دون إنترنت: لا فحوص حتى يعود (بمهلة تطول: 1، 2، 5، 15 دقيقة)
        db.commit()
        ids = [s.id for s in due_sources(db)]
        if net == "probe":  # انقطاع كشفته المصادر والوكيل يصل: بضعة مصادر فقط، ونجاح واحد منها يعني عودة الاتصال
            ids = ids[:netstate.CANARY_SOURCES]
        limit = netstate.catchup_limit(db)
        if limit is not None:
            ids = ids[:limit]  # بعد عودة الاتصال: على دفعات خلال خمس دقائق، لا كلها في دقيقة
    finally:
        db.close()
    for sid in ids:
        try:
            check_source_task.configure(queueing_lock=f"source-{sid}").defer(source_id=sid)
        except Exception:  # noqa: BLE001 — فحص معلّق للمصدر نفسه: لا نكرره
            pass
    return len(ids)


@bp.task(name="monitor.check_source", queue="monitor")
def check_source_task(source_id: int) -> dict:
    from marsad.db import get_db
    from marsad.models.monitoring import Source
    from marsad.monitor.service import check_source

    db = next(get_db())
    try:
        s = db.get(Source, source_id)
        if s is None or not s.active:
            return {}
        r = check_source(db, s)
        db.commit()
        return r
    finally:
        db.close()


@bp.periodic(cron="*/30 * * * *", periodic_id="monitor-recheck")
@bp.task(name="monitor.recheck", queue="monitor")
def monitor_recheck(timestamp: int) -> dict:
    """كل نصف ساعة: إعادة فحص المواد الحديثة لكشف التعديل والحذف."""
    from collections import Counter

    from marsad.db import get_db
    from marsad.monitor.service import items_to_recheck, recheck_item

    from marsad.ops import netstate

    db = next(get_db())
    out: Counter = Counter()
    try:
        if netstate.is_offline(db):
            return {"offline": 1}
        for item in items_to_recheck(db):
            out[recheck_item(db, item)] += 1
            db.commit()
    finally:
        db.close()
    return dict(out)


# كانت بساعة الحائط (41 2 * * *)؛ صارت في الصيانة التي لا تضيع إن كان الجهاز مطفأً (marsad.ops.maintenance)
@bp.task(name="ratings.snapshot", queue="system")
def ratings_snapshot(timestamp: int) -> int:
    """كل ليلة: لقطة مؤشرات لكل جهة، تحفظ التطوّر عبر الزمن بإصدار المنهجية."""
    from marsad.api.ratings import daily_snapshots
    from marsad.db import get_db

    db = next(get_db())
    try:
        return daily_snapshots(db)
    finally:
        db.close()


@bp.periodic(cron="* * * * *", periodic_id="alerts-tick")
@bp.task(name="alerts.tick", queue=QUEUE_FAST)
def alerts_tick(timestamp: int) -> dict:
    """كل دقيقة: مولّدات التنبيه (شائعة تنتشر، حملة، ما يتابعه المستخدم)، ثم الإرسال على تيليغرام، ثم التقارير التي حان موعدها."""
    from marsad.db import get_db
    from marsad.reports import alerts, core

    db = next(get_db())
    try:
        made = alerts.scan(db)
        for kind in core.due(db):
            core.generate(db, kind)
        db.commit()
        from marsad.tools import promises, tips

        try:
            tips.poll(db)  # البلاغات وربط الحسابات من بوت تيليغرام
            tips.answer_verdicts(db)
            tips.purge(db)
            promises.due_reminders(db)
            db.commit()
        except Exception:  # noqa: BLE001 — تعذّر تيليغرام لا يوقف التنبيهات
            db.rollback()
        from marsad.org import public_api, workflow

        try:
            workflow.sla_alerts(db)
            public_api.deliver(db)
            db.commit()
        except Exception:  # noqa: BLE001 — تعذّر نظام خارجي لا يوقف التنبيهات
            db.rollback()
        try:
            from marsad.newsroom import impact as newsroom_impact

            newsroom_impact.run_monthly(db)  # «تقرير الإدارة» الشهري في أول الشهر (K5 N21)
            db.commit()
        except Exception:  # noqa: BLE001 — تعذّر التقرير الشهري لا يوقف التنبيهات
            db.rollback()
        sent = alerts.dispatch(db)
        db.commit()
        return {"made": made, **sent}
    finally:
        db.close()


# كانت بساعة الحائط (37 6 * * *)؛ صارت في الصيانة التي لا تضيع إن كان الجهاز مطفأً (marsad.ops.maintenance)
@bp.task(name="foi.reminders", queue="system")
def foi_reminders(timestamp: int) -> dict:
    """كل صباح: تذكير بطلبات المعلومات التي تقترب مهلتها، وتنبيه بما تأخر الرد عليه."""
    from marsad.db import get_db
    from marsad.desk.foi import reminders

    db = next(get_db())
    try:
        out = reminders(db)
        db.commit()
        return out
    finally:
        db.close()


@bp.periodic(cron="*/5 * * * *", periodic_id="maintenance-tick")
@bp.task(name="system.maintenance", queue=QUEUE_HEAVY)
def maintenance_tick(timestamp: int) -> dict:
    """كل خمس دقائق: مهام الليل التي فات موعدها (الجهاز كان مطفأً) تعمل الآن، والثقيلة بعد عشر دقائق من البدء."""
    from marsad.db import get_db
    from marsad.ops import maintenance

    db = next(get_db())
    try:
        return maintenance.run_due(db)
    finally:
        db.close()


@bp.periodic(cron="* * * * *", periodic_id="backup-packages")
@bp.task(name="storage.backup_packages", queue="system")
def backup_packages(timestamp: int) -> int:
    """كل دقيقة: باقات النسخ الاحتياطي التي حان موعدها، وما فشل لأن القرص الخارجي لم يكن موصولًا (يُعاد حين يعود)."""
    from marsad.backups import run_due
    from marsad.db import get_db
    from marsad.transfer import prune_exports

    try:
        prune_exports()  # ملفات النقل التي لم تُنزَّل خلال 24 ساعة
    except OSError:
        pass
    db = next(get_db())
    try:
        n = len(run_due(db))
        from marsad.ops import offsite

        try:
            offsite.run_due(db)  # الحاسوب يسحب نسخة الخادم مرة في اليوم حين يكون متصلًا
        except Exception:  # noqa: BLE001 — السحب لا يوقف النسخ المحلية
            db.rollback()
        return n
    finally:
        db.close()


@bp.periodic(cron="23 3 * * *", periodic_id="daily-backup")
@bp.task(name="storage.backup", queue="system")
def daily_backup(timestamp: int) -> str:
    """نسخة احتياطية يومية على الجهاز (الخادم ينسخ بـ pg_dump عبر الأمر marsad backup)."""
    from marsad.config import get_settings
    from marsad.db import get_engine
    from marsad.transfer import backup_now

    if get_settings().mode == "server":
        return "server"
    from marsad.backups import DAILY_ID, packages
    from marsad.db import get_db

    db = next(get_db())
    try:
        if any(p["id"] == DAILY_ID for p in packages(db)):
            return "package"  # النسخة اليومية صارت باقة قابلة للتعديل تعمل بمهمة الباقات
    finally:
        db.close()
    return str(backup_now(get_engine()))


@bp.periodic(cron="*/10 * * * *", periodic_id="campaigns-scan")
@bp.task(name="campaigns.scan", queue="system")
def campaigns_scan(timestamp: int) -> dict:
    """كل عشر دقائق: الحملات المنسّقة المحتملة، و«عودة شائعة» للادّعاءات الجديدة. مؤشرات، والقرار للصحفي."""
    from marsad.api.campaigns import run_scan
    from marsad.db import get_db

    db = next(get_db())
    try:
        r = run_scan(db)
        db.commit()
        return {k: r[k] for k in ("posts", "clusters", "new", "updated", "returns")}
    finally:
        db.close()


@bp.periodic(cron="*/10 * * * *", periodic_id="observatory-tick")
@bp.task(name="observatory.tick", queue="system")
def observatory_tick(timestamp: int) -> dict:
    """كل عشر دقائق: مسودة النشرة الأسبوعية إن حان موعدها (لا تُنشر وحدها)، وتنبيه المواسم حين يرتفع ذكرها في الرصد."""
    from marsad.db import get_db
    from marsad.observatory import bulletin, seasons

    db = next(get_db())
    try:
        from marsad.features import is_off

        b = None if is_off(db, "observatory") else bulletin.run_due(db)  # «المزايا»: المرصد العام مطفأ = لا مسودة نشرة
        db.commit()
        seasons.ensure_seeded(db)
        n = seasons.scan(db)
        db.commit()
        return {"bulletin": b.id if b else None, "season_alerts": n}
    finally:
        db.close()


@bp.periodic(cron="*/5 * * * *", periodic_id="stats-facets")
@bp.task(name="stats.facets", queue="system")
def stats_facets(timestamp: int) -> int:
    """كل خمس دقائق: الحساب المسبق للإحصاءات (المحافظات في الأخبار الجديدة أو المعدّلة)."""
    from marsad.analytics.core import refresh_facets
    from marsad.db import get_db

    db = next(get_db())
    try:
        n = refresh_facets(db)
        db.commit()
        return n
    finally:
        db.close()


@bp.periodic(cron="*/15 * * * *", periodic_id="capabilities-tick")
@bp.task(name="capabilities.tick", queue="system")
def capabilities_tick(timestamp: int) -> dict:
    """كل ربع ساعة: متجهات المعنى لما جدّ (إن فُعّلت)، موجزات المراصد الشريكة (كل ست ساعات)، ومواعيد طلبات أصحاب البيانات."""
    from marsad import federation, pdpl, semantic
    from marsad.db import get_db

    db = next(get_db())
    try:
        from marsad.features import is_off

        out = {"partners": 0 if is_off(db, "partners") else federation.refresh_all(db)}  # «المزايا»: الشركاء مطفأة = لا جلب
        db.commit()
        out["vectors"] = semantic.index_pending(db)
        db.commit()
        out["pdpl_due"] = pdpl.due_notifications(db)
        db.commit()
        return out
    finally:
        db.close()



@bp.periodic(cron="*/5 * * * *", periodic_id="security-tick")
@bp.task(name="security.tick", queue="system")
def security_tick(timestamp: int) -> dict:
    """كل خمس دقائق: ختم سطور سجل العمليات بالتسلسل، وختم رأسه زمنيًا مرة في اليوم (إن فُعّلت جهة الختم)،
    والموجز الأسبوعي للعمليات الحساسة «من رأى ماذا»، وتقريب موقع الصحفي في اللقطات الميدانية بعد 30 يومًا."""
    from marsad import audit
    from marsad.db import get_db
    from marsad.org import sensitive

    db = next(get_db())
    try:
        out = {"sealed": audit.seal(db)}
        db.commit()
        out["anchored"] = audit.anchor_daily(db)
        db.commit()
        out["digest"] = sensitive.weekly(db)
        db.commit()
        from marsad.deskx import field

        out["coarsened"] = field.coarsen_old(db)  # موقع الصحفي في اللقطات بعد 30 يومًا: تقريبي
        db.commit()
        return out
    finally:
        db.close()


# ---------- الموثوقية (J3) ----------

# كانت بساعة الحائط (13 4 * * *)؛ صارت في الصيانة التي لا تضيع إن كان الجهاز مطفأً (marsad.ops.maintenance)
@bp.task(name="storage.restore_drill", queue=QUEUE_HEAVY)
def restore_drill(timestamp: int) -> list:
    """كل ليلة: الباقات المجدولة التي لم يُجرَّب استردادها منذ 28 يومًا تُسترد في نسخة مؤقتة (مرة في الشهر لكل باقة)."""
    from marsad import backups
    from marsad.db import get_db

    db = next(get_db())
    try:
        return [backups.restore_drill(db, pid, full=False)["ok"] for pid in backups.drill_due(db)]  # الشهري بعيّنة
    finally:
        db.close()


# كانت بساعة الحائط (47 3 * * *)؛ صارت في الصيانة التي لا تضيع إن كان الجهاز مطفأً (marsad.ops.maintenance)
@bp.task(name="search.reconcile", queue=QUEUE_HEAVY)
def search_reconcile(timestamp: int) -> dict:
    """كل ليلة: فهرس بحث ينقصه ما في القاعدة (تعطّل Meilisearch أثناء الرصد) يُعاد بناؤه."""
    from marsad import search_health
    from marsad.db import get_db

    db = next(get_db())
    try:
        return search_health.reconcile(db)
    finally:
        db.close()


# ---------- البث الصوتي (K6) ----------

@bp.periodic(cron="*/10 * * * *", periodic_id="audio-sources-tick")
@bp.task(name="reach.audio_tick", queue=QUEUE_HEAVY)
def audio_sources_tick(timestamp: int) -> dict:
    """كل عشر دقائق: حلقات البودكاست الجديدة (كل ساعة لكل مصدر)، وتسجيل البث المباشر في نوافذه قطعًا من 30 ثانية تُفرَّغ وتُحذف."""
    from marsad.db import get_db
    from marsad.reach import audio

    db = next(get_db())
    try:
        from marsad.features import is_off

        if is_off(db, "audio_sources"):  # «المزايا»: البث الصوتي مطفأ = لا تسجيل ولا تفريغ
            return {"skipped": "feature_off"}
        return audio.tick(db)
    finally:
        db.close()
