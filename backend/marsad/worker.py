"""العامل المستقل (نسخة الخادم): python -m marsad.worker

ثلاثة عمّال في العملية نفسها، لكل مجموعة طوابير تزامنها، فلا توقف نسخة احتياطية طويلة رصد المصادر ولا النبضة:
- fast: النبضة، التنبيهات، وجدولة فحص المصادر (مهام دقيقة لا تنتظر شيئًا)
- monitor: فحص المصادر وإعادة فحص المواد (عدة فحوص معًا على PostgreSQL، وواحد على SQLite)
- system: المهام الثقيلة (النسخ الاحتياطي، لقطات التقييم، الحملات، المرصد، الإحصاءات)
"""

from __future__ import annotations

import asyncio
import logging
import os
import signal

from marsad.core.paths import ensure_storage
from marsad.db import get_engine, init_engine, migrate
from marsad.tasks import QUEUE_FAST, QUEUE_HEAVY, QUEUE_MONITOR, build_app, ensure_queue_schema

log = logging.getLogger("marsad.worker")


def pools(sqlite: bool | None = None) -> list[dict]:
    """مجموعات الطوابير وتزامن كل منها. MARSAD_WORKER_MONITOR / MARSAD_WORKER_HEAVY تغيّران العدد."""
    if sqlite is None:
        try:
            sqlite = get_engine().dialect.name == "sqlite"
        except Exception:  # noqa: BLE001
            sqlite = False
    mon = 1 if sqlite else int(os.environ.get("MARSAD_WORKER_MONITOR", "4") or 4)  # SQLite يقفل القاعدة للكاتب الثاني
    heavy = int(os.environ.get("MARSAD_WORKER_HEAVY", "1") or 1)
    return [{"name": "fast", "queues": [QUEUE_FAST], "concurrency": 2},
            {"name": "monitor", "queues": [QUEUE_MONITOR], "concurrency": max(1, mon)},
            {"name": "heavy", "queues": [QUEUE_HEAVY], "concurrency": max(1, heavy)}]


async def run(app=None, **options) -> None:
    app = app or build_app()
    async with app.open_async():
        if "queues" in options:  # عامل واحد لطوابير محددة (الاختبارات، أو تشغيل يدوي)
            await app.run_worker_async(**options)
            return
        options.pop("install_signal_handlers", None)
        await asyncio.gather(*(app.run_worker_async(**options, install_signal_handlers=False, name=p["name"],
                                                    queues=p["queues"], concurrency=p["concurrency"])
                               for p in pools()))


def _load_dialect() -> None:
    """كلمات العامية التي أضافها المدير تصل إلى مطابقة العامل أيضًا (K3)."""
    from marsad.db import get_db
    from marsad.quality import load_extra_dialect

    db = next(get_db())
    try:
        load_extra_dialect(db)
    except Exception:  # noqa: BLE001 — القاموس المضمّن يكفي إن تعذّرت القراءة
        log.warning("dialect extras not loaded", exc_info=True)
    finally:
        db.close()


def main() -> None:
    from marsad.core import logs

    logs.setup(None)  # المخرج القياسي (docker logs) دون أرقام هواتف أو بريد
    ensure_storage()
    init_engine()
    migrate()
    ensure_queue_schema(get_engine())
    _load_dialect()

    async def _main() -> None:
        task = asyncio.ensure_future(run())
        loop = asyncio.get_running_loop()
        for sig in (signal.SIGINT, signal.SIGTERM):
            try:
                loop.add_signal_handler(sig, task.cancel)
            except (NotImplementedError, RuntimeError):  # ويندوز
                pass
        try:
            await task
        except asyncio.CancelledError:
            log.info("أُوقف العامل")

    asyncio.run(_main())


if __name__ == "__main__":
    main()
