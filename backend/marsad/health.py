"""إشارات «صحة النظام» التي تكشف المشكلات قبل أن يشعر بها الصحفي:
طوابير العامل وتأخر كل منها وأطول مهمة جارية، نسخ ومهام عالقة في «تعمل»، ذاكرة الخادم، نمو القاعدة أسبوعيًا،
فهرس البحث مقابل القاعدة، آخر اختبار استرداد، وتنبيهات بالعربية مع ما يُفعل لكل منها."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

from sqlalchemy import text
from sqlalchemy.orm import Session

from marsad.core.arabic import count_ar

SIZES_KEY = "health.db_sizes"
CATCH_ALL = "{path:path}"  # مسار الواجهة العام (وأي طلب لعنوان غير موجود): لا معنى له للمدير


def memory() -> dict:
    try:
        import psutil

        p = psutil.Process()
        vm = psutil.virtual_memory()
        return {"rss": p.memory_info().rss, "available": vm.available, "total": vm.total}
    except Exception:  # noqa: BLE001 — psutil غير متاح على منصة نادرة
        return {"rss": None, "available": None, "total": None}


def queues(db: Session) -> list[dict] | None:
    """PostgreSQL: لكل طابور ما ينتظر وأقدمه، وما يعمل الآن وأطوله. SQLite (التطوير): لا طابور دائم."""
    if db.get_bind().dialect.name != "postgresql":
        return None
    try:
        if not db.execute(text("SELECT to_regclass('procrastinate_jobs')")).scalar():
            return None
        now = datetime.now(timezone.utc)
        rows = db.execute(text(
            "SELECT j.queue_name, j.status, count(*), min(coalesce(j.scheduled_at, e.at)), "
            "(SELECT j2.task_name FROM procrastinate_jobs j2 WHERE j2.queue_name = j.queue_name AND j2.status = j.status "
            " ORDER BY j2.id LIMIT 1) "
            "FROM procrastinate_jobs j LEFT JOIN LATERAL (SELECT min(at) AS at FROM procrastinate_events "
            "WHERE job_id = j.id AND type IN ('deferred','started')) e ON true "
            "WHERE j.status IN ('todo','doing') GROUP BY j.queue_name, j.status")).all()
    except Exception:  # noqa: BLE001 — صفحة تشخيص: رقم تعذّر لا يفشلها
        db.rollback()
        return None
    out: dict[str, dict] = {}
    for q, status, n, oldest, task in rows:
        r = out.setdefault(q, {"queue": q, "waiting": 0, "oldest_wait_s": 0, "running": 0, "longest_s": 0, "longest_task": None})
        age = int((now - oldest).total_seconds()) if oldest else 0
        if status == "todo":
            r["waiting"], r["oldest_wait_s"] = n, max(0, age)
        else:
            r["running"], r["longest_s"], r["longest_task"] = n, max(0, age), task
    return sorted(out.values(), key=lambda r: r["queue"])


def stuck(db: Session) -> dict:
    from sqlalchemy import select

    from marsad import backups
    from marsad.core import jobs
    from marsad.models import SystemSetting

    pk = [{"id": p["id"], "name": p["name"], "since": p.get("last_started_at"), "stale": backups.is_stale(p)}
          for p in backups.packages(db) if p.get("last_status") == "running"]
    running = stale = 0
    for row in db.scalars(select(SystemSetting).where(SystemSetting.key.like("job.%"))):
        j = row.value if isinstance(row.value, dict) else {}
        if j.get("status") == "running":
            running += 1
            stale += jobs._stale(j)
    return {"backups": pk, "jobs_running": running, "jobs_stale": stale}


def db_growth(db: Session, size: int | None) -> dict:
    """عيّنة يومية لحجم القاعدة (آخر 60 يومًا)، والنمو خلال الأيام السبعة الأخيرة."""
    from marsad.models import SystemSetting

    if size is None:
        return {"week_bytes": None, "samples": 0}
    row = db.get(SystemSetting, SIZES_KEY)
    samples = list(row.value) if row is not None and isinstance(row.value, list) else []
    today = date.today().isoformat()
    if not samples or samples[-1][0] != today:
        samples = (samples + [[today, int(size)]])[-60:]
        try:
            if row is None:
                db.add(SystemSetting(key=SIZES_KEY, value=samples))
            else:
                row.value = samples
            db.commit()
        except Exception:  # noqa: BLE001 — عيّنة تشخيص
            db.rollback()
    cut = (date.today() - timedelta(days=7)).isoformat()
    older = [s for s in samples if s[0] <= cut]
    base = older[-1] if older else (samples[0] if len(samples) > 1 else None)
    return {"week_bytes": int(size) - int(base[1]) if base else None, "since": base[0] if base else None,
            "samples": len(samples)}


def warnings(h: dict) -> list[dict]:
    """تنبيهات بلغة الصحفي: ما المشكلة، وما يُفعل لها."""
    out: list[dict] = []
    age = h.get("worker_age_s")
    server = h.get("mode") == "server"
    if age is None or age >= 180:
        out.append({"level": "err", "text": "المهام في الخلفية لا تعمل: لا تُنسخ البيانات تلقائيًا ولا تُفحص المصادر ولا تُرسل التنبيهات.",
                    "fix": "شغّل العامل: docker compose up -d worker" if server else "أعد تشغيل البرنامج. إن تكرر فنزّل ملف التشخيص وأرسله للمسؤول."})
    for q in h.get("queues") or []:
        if q["oldest_wait_s"] > 600:
            out.append({"level": "warn", "text": f"طابور «{q['queue']}» متأخر: أقدم مهمة تنتظر منذ {count_ar(q['oldest_wait_s'] // 60, 'minute', genitive=True)}.",
                        "fix": "مهمة طويلة تشغل العامل" + (f" ({q['longest_task']})" if q.get("longest_task") else "") + ". انتظر انتهاءها، أو زد عدد العمّال على الخادم."})
    for b in (h.get("stuck") or {}).get("backups", []):
        if b["stale"]:
            out.append({"level": "warn", "text": f"النسخة «{b['name']}» توقفت في منتصفها.", "fix": "شغّلها من جديد من «النسخ الاحتياطي»."})
    for p in (h.get("backups") or {}).get("packages", []):
        if p.get("scheduled") and p.get("last_status") == "error":
            out.append({"level": "err", "text": f"آخر نسخة «{p['name']}» فشلت: {p.get('last_message') or ''}",
                        "fix": "افتح «النسخ الاحتياطي» وشغّلها الآن؛ إن كان القرص غير موصول فصِله أو غيّر مكان الحفظ."})
        if p.get("scheduled") and p.get("last_run_at") and p.get("last_drill_ok") is False:
            out.append({"level": "err", "text": f"اختبار استرداد «{p['name']}» في نسخة مؤقتة لم ينجح.",
                        "fix": "افتح «النسخ الاحتياطي» ← «جرّب الاسترداد في نسخة مؤقتة» واقرأ السبب."})
    mem = h.get("memory") or {}
    if mem.get("available") is not None and mem["available"] < 512 * 1024 * 1024:
        out.append({"level": "warn", "text": "الذاكرة المتاحة في الجهاز أقل من 512 ميغابايت.",
                    "fix": "أغلق البرامج الأخرى. النسخ الاحتياطي يحتاج نحو 300 ميغابايت أثناء عمله."})
    need = (h.get("db_bytes") or 0) * 2
    for d in h.get("disks") or []:
        if d.get("free") is not None and need and d["free"] < need and "النسخ" in d.get("label", ""):
            out.append({"level": "err", "text": "النسخة الاحتياطية تحتاج مساحة أكثر مما في قرص النسخ.",
                        "fix": "انسخ إلى قرص خارجي أولًا، أو غيّر مكان النسخ من «التخزين والإعدادات»."})
    snap = h.get("snapshots_bytes") or 0
    old = [x for x in h.get("snapshots") or [] if not x.get("rollback_point")]
    data = next((d for d in h.get("disks") or [] if d.get("label") == "البيانات"), None)
    if old and data and data.get("free") is not None and data["free"] < (h.get("db_bytes") or 0) * 2 + snap:
        from marsad.core.arabic import size_ar

        out.append({"level": "warn", "text": f"نسخ قاعدة البيانات من التحديثات السابقة تشغل {size_ar(snap)} على قرص البيانات، والمساحة الحرة قليلة.",
                    "fix": "«صحة النظام» ← بطاقة «الجهاز» ← «أفرغ المساحة» (تبقى نقطة الرجوع الحالية)."})
    s = h.get("search") or {}
    if s.get("available") and s.get("reachable") is False:
        out.append({"level": "warn", "text": "محرك البحث لا يجيب؛ البحث يعمل من القاعدة (أبطأ).", "fix": "أعد تشغيل البرنامج."})
    lag = sum(k["lag"] or 0 for k in s.get("kinds", []))
    if lag:
        out.append({"level": "warn", "text": f"فهرس البحث متأخر بـ {count_ar(lag, 'item')}: لا تظهر في نتائج البحث.",
                    "fix": "اضغط «أعد بناء الفهرس» (يعمل في الخلفية دقائق)."})
    return out


def signals(db: Session, base: dict) -> dict:
    """ما يُضاف إلى رد /api/admin/system-health."""
    from marsad import backups, search_health
    from marsad.config import get_settings

    out = {"mode": get_settings().mode, "memory": memory(), "queues": queues(db), "stuck": stuck(db),
           "growth": db_growth(db, base.get("db_bytes")), "backups": backups.health(db)}
    from marsad.transfer import snapshots

    snaps = snapshots(db.get_bind())  # نسخ القاعدة قبل التحديثات (الجهاز): تُعدّ في المساحة (Q5)
    out["snapshots"], out["snapshots_bytes"] = snaps, sum(x["bytes"] for x in snaps)
    try:
        out["search"] = search_health.counts(db)
    except Exception:  # noqa: BLE001
        db.rollback()
        out["search"] = {"available": False}
    out["slowest"] = [r for r in base.get("slowest") or [] if CATCH_ALL not in r["route"]]
    out["warnings"] = warnings({**base, **out})
    try:  # K2: سجل الوصول دون عناوين الزوار، رأس سجل العمليات المتسلسل، موجة البلاغات
        from marsad.deskx import abuse

        sec = abuse.health(db)
        out["warnings"] += sec.pop("warnings")
        out["security"] = sec
    except Exception:  # noqa: BLE001 — صفحة تشخيص: لا تفشل كلها
        db.rollback()
    try:  # K4: الإصدار، الاتصال، الصيانة الليلية، ذاكرة البرنامج كله، الأقراص، النسخة خارج الخادم
        from marsad.ops import signals

        ops = signals.collect(db)
        out["warnings"] += ops.pop("ops_warnings")
        out["ops"] = ops
    except Exception:  # noqa: BLE001 — صفحة تشخيص: لا تفشل كلها
        db.rollback()
    return out
