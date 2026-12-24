"""الموثوقية من الواجهة: فتح «ملف النقل» على جهاز جديد أو بديلًا عن كل البيانات، «جرّب الاسترداد في نسخة مؤقتة»،
إعادة بناء فهرس البحث، وملف التشخيص لصفحة «صحة النظام»."""

from __future__ import annotations

import os

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import Response
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from marsad.api.deps import client_ip, require
from marsad.core import jobs
from marsad.db import get_db
from marsad.models import User

router = APIRouter(tags=["reliability"])
manage_system = require("system.manage")
IMPORT_KIND = "transfer.import"
UPLOAD_LIMIT = 640 * 1024 * 1024  # حد الرفع العام للخادم (650 ميغابايت)؛ الأكبر يُفتح بالأمر في الدليل
TOO_BIG = ("ملف النقل أكبر من 640 ميغابايت. افتحه بالأمر على الجهاز الجديد: "
           "marsad-server transfer import الملف (الجهاز) أو marsad import الملف (الخادم).")


def _do_import(db: Session, progress, path: str, passphrase: str, force: bool, actor_email: str = "") -> dict:
    from marsad import transfer
    from marsad.db import get_engine
    from marsad.models import SessionToken

    db.close()
    progress(1, 3)
    try:
        r = transfer.import_bundle(get_engine(), __import__("pathlib").Path(path), passphrase, force=force)
    except transfer.TransferError as e:
        raise ValueError(str(e)) from None
    progress(2, 3)
    from marsad.db import get_db as _g

    s = next(_g())
    try:
        # الحسابات صارت حسابات الملف: لا تبقى جلسة من قبله (رقم المستخدم نفسه قد يعني شخصًا آخر الآن)
        s.execute(delete(SessionToken))
        from marsad.audit import record

        record(s, None, "transfer.import", "file", os.path.basename(path)[:120], None,
               {"records": sum(r["tables"].values()), "files": r["files"], "from": r["from"], "by": actor_email or "الإعداد الأول"})
        s.commit()
    finally:
        s.close()
    progress(3, 3)
    return {"records": sum(r["tables"].values()), "files": r["files"], "from": r["from"], "warnings": r["warnings"]}


def _spool(f: UploadFile) -> str:
    name = (f.filename or "").lower()
    if not name.endswith(".marsad"):
        raise HTTPException(422, "اختر ملف نقل من «مرصد التحقق» (ينتهي بـ ‎.marsad)")
    path, _size = jobs.spool(f, UPLOAD_LIMIT, TOO_BIG)
    return path


@router.post("/api/setup/import")
def setup_import(request: Request, file: UploadFile = File(...), passphrase: str = Form(..., max_length=1024),
                 setup_code: str = Form("", max_length=64), db: Session = Depends(get_db)):
    """على جهاز أو خادم جديد قبل إنشاء أي حساب: افتح ملف النقل بدل إنشاء حساب مدير. الحسابات وكلمات السر من الملف."""
    from marsad.auth import setup_code as sc

    err = sc.check(setup_code, client_ip(request))
    if err:
        raise HTTPException(403, err)
    if db.scalar(select(func.count(User.id))):
        raise HTTPException(409, "البرنامج مُعدّ مسبقًا. لاستبدال كل البيانات بملف نقل: «الإدارة ← التخزين والإعدادات ← ملف النقل».")
    if len(passphrase) < 8:
        raise HTTPException(422, "عبارة المرور 8 أحرف على الأقل")
    path = _spool(file)

    def run(s, progress, p, pp):
        out = _do_import(s, progress, p, pp, False)
        sc.consume()  # رمز الإعداد لا يصلح بعد الاستيراد
        return out

    return jobs.start(IMPORT_KIND, None, run, path, passphrase, title="فتح ملف النقل")


@router.get("/api/transfer-import/{job_id}")
def import_status(job_id: str):
    """حالة فتح ملف النقل دون جلسة (الاستيراد يبدّل الحسابات وينهي الجلسات). رقم المهمة عشوائي لا يُخمَّن."""
    s = jobs.status(job_id[:40]) if job_id.isalnum() else None
    if s is None or s.get("kind") != IMPORT_KIND:
        raise HTTPException(404, "غير موجود")
    return {k: s.get(k) for k in ("id", "status", "percent", "error", "result", "started_at", "finished_at")}


@router.post("/api/admin/transfer/import")
def admin_import(file: UploadFile = File(...), passphrase: str = Form(..., max_length=1024), password: str = Form(..., max_length=1024),
                 confirm: str = Form(..., max_length=40), actor: User = Depends(manage_system), db: Session = Depends(get_db)):
    """يستبدل كل البيانات بما في ملف النقل (بعد نسخة أمان كاملة من الوضع الحالي). يحتاج كلمة سر المدير وكتابة «استبدل»."""
    from marsad.audit import record
    from marsad.auth import service as auth
    from marsad.db import get_engine
    from marsad.transfer import backup_now

    try:
        auth._ph.verify(actor.password_hash or "", password)
    except Exception:  # noqa: BLE001
        raise HTTPException(403, "كلمة المرور غير صحيحة") from None
    if confirm.strip() != "استبدل":
        raise HTTPException(422, "اكتب «استبدل» للتأكيد")
    if len(passphrase) < 8:
        raise HTTPException(422, "عبارة المرور 8 أحرف على الأقل")
    path = _spool(file)
    record(db, actor, "transfer.import_start", "file", (file.filename or "")[:120])
    db.commit()
    db.close()
    safety = backup_now(get_engine())  # كل ما في القاعدة الآن، يُستعاد من «نسخ الإصدار السابق» إن كان الاستيراد خطأ

    def run(s, progress, p, pp):
        out = _do_import(s, progress, p, pp, True, actor.email)
        return {**out, "safety_copy": safety.name}

    return {**jobs.start(IMPORT_KIND, actor.id, run, path, passphrase, title="فتح ملف النقل"), "safety_copy": safety.name}


@router.post("/api/admin/backup/packages/{pid}/drill")
def backup_drill(pid: str, actor: User = Depends(manage_system), db: Session = Depends(get_db)):
    """«جرّب الاسترداد في نسخة مؤقتة»: في الخلفية؛ النتيجة في «صحة النسخ» وفي حالة المهمة."""
    from marsad import backups
    from marsad.audit import record

    pkg = next((p for p in backups.packages(db) if p["id"] == pid), None)
    if pkg is None:
        raise HTTPException(404, "الباقة غير موجودة")
    if not pkg.get("last_file"):
        raise HTTPException(422, "لا نسخة بعد لهذه الباقة. انسخ أولًا ثم جرّب الاسترداد.")
    record(db, actor, "backup.drill", "backup", pid, None, {"name": pkg["name"]})
    db.commit()

    def run(s, progress, p):
        try:
            return backups.restore_drill(s, p, progress)
        except backups.BackupError as e:
            raise ValueError(str(e)) from None

    return jobs.start("backup.drill", actor.id, run, pid, title="جرّب الاسترداد في نسخة مؤقتة")


@router.post("/api/admin/search/rebuild")
def search_rebuild(actor: User = Depends(manage_system), db: Session = Depends(get_db)):
    """«أعد بناء الفهرس»: كل فهارس البحث من القاعدة، في الخلفية."""
    from marsad import search, search_health
    from marsad.audit import record

    if not search.available():
        raise HTTPException(422, "البحث يعمل من قاعدة البيانات مباشرة على هذا التثبيت؛ لا فهرس يُعاد بناؤه.")
    record(db, actor, "search.rebuild", "search", "")
    db.commit()
    return jobs.start("search.rebuild", actor.id, lambda s, progress: search_health.reconcile(s, force=True),
                      title="إعادة بناء فهرس البحث")


@router.get("/api/admin/system-health/diagnostics")
def diagnostics(actor: User = Depends(manage_system), db: Session = Depends(get_db)):
    """ملف التشخيص: آخر 2 ميغابايت من كل سجل (دون هواتف وبريد)، والإصدار، وصفحة «صحة النظام». لا صفوف بيانات."""
    from datetime import datetime

    from marsad.api.admin import system_health
    from marsad.audit import record
    from marsad.core import logs

    body = logs.diagnostics(system_health(actor, db))
    record(db, actor, "system.diagnostics", "system", "")
    db.commit()
    name = f"marsad-diagnostics-{datetime.now():%Y%m%d-%H%M}.zip"
    return Response(body, media_type="application/zip", headers={"Content-Disposition": f'attachment; filename="{name}"',
                                                                  "X-Content-Type-Options": "nosniff"})
