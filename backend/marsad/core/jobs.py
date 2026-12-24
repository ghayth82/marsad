"""مهام الخلفية للاستيراد الكبير (قوائم العقوبات، ملفات الأرقام الرسمية، قوائم المصادر الطويلة).

الطلب يعيد فورًا {"job": المعرّف، "status": "running"}، والواجهة تسأل GET /api/jobs/{id} فتعرض «جارٍ الاستيراد: 40%».
العمل في خيط داخل عملية الخادم بجلسة قاعدة بيانات خاصة به، والتقدّم في الذاكرة؛ البداية والنهاية تُحفظان في
system_settings («job.<id>») فتبقى النتيجة بعد إعادة تحميل الصفحة. ملف الرفع يُنقل إلى مجلد مؤقت ويُحذف بعد الانتهاء.

MARSAD_JOBS_INLINE=1 (للاختبارات): تُنفَّذ المهمة في الطلب نفسه، والنتيجة جاهزة فور الرد.
"""

from __future__ import annotations

import logging
import os
import threading
import time
import uuid
from collections.abc import Callable
from datetime import datetime, timezone

log = logging.getLogger(__name__)
_STATE: dict[str, dict] = {}
_LOCK = threading.Lock()
KEEP_SECONDS = 24 * 3600


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _persist(job: dict) -> None:
    from marsad.db import get_db
    from marsad.models import SystemSetting

    db = next(get_db())
    try:
        row = db.get(SystemSetting, f"job.{job['id']}")
        if row is None:
            db.add(SystemSetting(key=f"job.{job['id']}", value=dict(job)))
        else:
            row.value = dict(job)
        db.commit()
    except Exception:  # noqa: BLE001 — حفظ الحالة لا يوقف المهمة
        db.rollback()
        log.exception("persist job state")
    finally:
        db.close()


def _set(job_id: str, **kw) -> dict:
    with _LOCK:
        job = _STATE.setdefault(job_id, {"id": job_id})
        job.update(kw)
        if job.get("total") and job.get("status") == "running":
            job["percent"] = max(0, min(100, int(100 * (job.get("done") or 0) / max(1, job["total"]))))
        return dict(job)


def start(kind: str, owner_id: int | None, fn: Callable[..., dict], *args, title: str = "") -> dict:
    """يبدأ fn(db, progress, *args) في الخلفية. progress(done, total) يحدّث النسبة. يعيد حالة المهمة."""
    job_id = uuid.uuid4().hex[:16]
    job = _set(job_id, kind=kind, owner=owner_id, title=title, status="running", done=0, total=0, percent=0,
               started_at=_now(), finished_at=None, result=None, error="")
    _persist(job)

    def progress(done: int, total: int) -> None:
        _set(job_id, done=int(done), total=int(total))

    def run() -> None:
        from marsad.db import get_db

        db = next(get_db())
        try:
            res = fn(db, progress, *args)
            db.commit()
            j = _set(job_id, status="done", result=res, percent=100, finished_at=_now())
        except Exception as e:  # noqa: BLE001 — الخطأ يظهر للمستخدم برسالة لا بخطأ داخلي
            db.rollback()
            msg = str(e) if isinstance(e, ValueError) and str(e) else "تعذّر إكمال الاستيراد. حاول ثانية، وإن تكرر فأخبر المسؤول."
            if not isinstance(e, ValueError):
                log.exception("background job %s", kind)
            j = _set(job_id, status="error", error=msg, finished_at=_now())
        finally:
            db.close()
            for a in args:  # ملفات الرفع المؤقتة
                if isinstance(a, str) and a.startswith(_tmp_root()) and os.path.exists(a):
                    try:
                        os.remove(a)
                    except OSError:
                        pass
        _persist(j)

    if os.environ.get("MARSAD_JOBS_INLINE") == "1":
        run()
    else:
        threading.Thread(target=run, name=f"job-{kind}", daemon=True).start()
    return {**(status(job_id) or job), "job": job_id}


def status(job_id: str) -> dict | None:
    with _LOCK:
        if job_id in _STATE:
            return dict(_STATE[job_id])
    from marsad.db import get_db
    from marsad.models import SystemSetting

    db = next(get_db())
    try:
        row = db.get(SystemSetting, f"job.{job_id}")
        return dict(row.value) if row is not None and isinstance(row.value, dict) else None
    finally:
        db.close()


def _tmp_root() -> str:
    from marsad.core.paths import ensure_storage

    return str(ensure_storage().tmp)


def spool(upload, limit: int, too_big: str) -> tuple[str, int]:
    """ينسخ ملف الرفع إلى مجلد البرنامج المؤقت (بحد أعلى) دون تحميله كله في الذاكرة. يعيد (المسار، الحجم)."""
    import shutil
    import tempfile

    from fastapi import HTTPException

    fh = upload.file
    fh.seek(0, 2)
    size = fh.tell()
    fh.seek(0)
    if size > limit:
        raise HTTPException(413, too_big)
    fd, path = tempfile.mkstemp(prefix="import-", dir=_tmp_root())
    with os.fdopen(fd, "wb") as out:
        shutil.copyfileobj(fh, out, 1024 * 1024)
    return path, size


def wait(job_id: str, timeout: float = 30.0) -> dict | None:
    """للاختبارات: ينتظر انتهاء المهمة."""
    end = time.time() + timeout
    while time.time() < end:
        s = status(job_id)
        if s and s.get("status") != "running":
            return s
        time.sleep(0.05)
    return status(job_id)
