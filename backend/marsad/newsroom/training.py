"""مسارات تدريب الفريق وفترة التجربة (N15).

- «مسار الصحفي»: دروس المرصد الستة (تُحسب من تقدّم الصحفي نفسه) وخطوات عملية يؤكدها المحرّر.
- «مسار المحرّر»: الاعتماد، التصحيح، الخصوصية، المخاطر القانونية؛ يؤكدها المدير.
- إتمام المسار يُعطي رقم شهادة داخليًا، ويظهر في صف المستخدم وفي «سجل تدريب الفريق» للممول.
- فترة التجربة (اختيارية): أول N أحكام للصحفي الجديد يعتمدها غيره دائمًا، حتى لو توقفت «المراجعة الثنائية».
لا تقسيم بالجنس ولا بغيره هنا: إن طلبه ممول فهو حقل يصرّح به صاحبه، متوقف افتراضيًا، ويُعدّ مجموعًا فقط.
"""

from __future__ import annotations

import secrets

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from marsad.audit import record
from marsad.db import utcnow
from marsad.models import User
from marsad.models.claims import Verdict
from marsad.models.newsroom import StaffTraining
from marsad.newsroom.common import NewsroomError, names
from marsad.newsroom.policy import PROBATION_KEY
from marsad.rbac.service import PermissionError_, approvers, get_setting, set_setting

TRACKS = {
    "journalist": {"title": "مسار الصحفي", "steps": [
        ("lesson:sift", "درس منهج SIFT"), ("lesson:lateral", "درس القراءة الجانبية"), ("lesson:images", "درس فحص الصور"),
        ("lesson:numbers", "درس فحص الأرقام"), ("lesson:quotes", "درس فحص الاقتباس"), ("lesson:deepfakes", "درس التزييف العميق"),
        ("practice:evidence", "تحقق تدريبي كامل بأدلة ودرجاتها، راجعه محرّر"),
        ("practice:privacy", "فحص الخصوصية قبل الرد على الجمهور"),
        ("practice:methodology", "قرأ منهجيتنا وسياستنا التحريرية")]},
    "editor": {"title": "مسار المحرّر", "steps": [
        ("editor:approval", "الاعتماد ودرجات الدليل ومكتب الاعتماد"), ("editor:corrections", "التصحيح العلني والاعتراضات"),
        ("editor:privacy", "حماية البيانات الشخصية وأرقام المرسلين"), ("editor:legal", "المخاطر القانونية والحفظ القانوني"),
        ("editor:prepublish", "قائمة «قبل النشر» وحق الرد")]},
}


def probation(db: Session) -> int:
    return max(0, min(100, int((get_setting(db, PROBATION_KEY, {}) or {}).get("verdicts", 0) or 0)))


def set_probation(db: Session, actor: User, n: int) -> int:
    if not 0 <= int(n) <= 100:
        raise NewsroomError("عدد أحكام فترة التجربة بين 0 و100.")
    set_setting(db, PROBATION_KEY, {"verdicts": int(n)}, actor)
    db.flush()
    return int(n)


def approved_count(db: Session, user_id: int) -> int:
    return db.scalar(select(func.count(Verdict.id)).where(Verdict.author_id == user_id, Verdict.status == "approved")) or 0


def in_probation(db: Session, user_id: int | None) -> bool:
    n = probation(db)
    if not n or not user_id:
        return False
    done = db.scalar(select(StaffTraining.id).where(StaffTraining.user_id == user_id, StaffTraining.step == "probation_end"))
    return done is None and approved_count(db, user_id) < n


def check_probation(db: Session, approver: User, v: Verdict) -> None:
    """يُستدعى قبل الاعتماد: صاحب حكم في فترة التجربة لا يعتمد حكمه بنفسه (ما دام هناك معتمِد آخر)."""
    if v.author_id != approver.id or not in_probation(db, v.author_id):
        return
    if any(u.id != approver.id for u in approvers(db, "verdicts.approve")):
        raise PermissionError_(f"فترة التجربة: أول {probation(db)} أحكام لصحفي جديد يعتمدها محرّر غيره.")


def _lesson_done(db: Session, user_id: int) -> set[str]:
    from marsad.models.classroom import LessonProgress

    return {f"lesson:{k}" for k in db.scalars(select(LessonProgress.lesson_key).where(LessonProgress.user_id == user_id,
                                                                                      LessonProgress.completed_at.is_not(None)))}


def progress(db: Session, user: User) -> dict:
    marks = {(m.track, m.step): m for m in db.scalars(select(StaffTraining).where(StaffTraining.user_id == user.id))}
    lessons = _lesson_done(db, user.id)
    out = {}
    for key, t in TRACKS.items():
        steps = [{"key": k, "title": title, "done": k in lessons or (key, k) in marks,
                  "auto": k.startswith("lesson:")} for k, title in t["steps"]]
        cert = marks.get((key, "done"))
        out[key] = {"title": t["title"], "steps": steps, "done": sum(s["done"] for s in steps), "total": len(steps),
                    "completed": cert is not None, "cert_no": cert.cert_no if cert else "",
                    "completed_at": cert.done_at.isoformat() if cert else None}
    n = probation(db)
    return {"user_id": user.id, "name": user.full_name or user.email, "tracks": out,
            "probation": {"on": in_probation(db, user.id), "limit": n, "approved": approved_count(db, user.id)} if n else None}


def mark(db: Session, actor: User, user: User, track: str, step: str, done: bool = True) -> dict:
    if track not in TRACKS:
        raise NewsroomError("مسار غير معروف")
    keys = {k for k, _ in TRACKS[track]["steps"]} | {"done"}
    if step == "probation_end":
        keys.add(step)
    if step not in keys:
        raise NewsroomError("خطوة غير معروفة")
    row = db.scalar(select(StaffTraining).where(StaffTraining.user_id == user.id, StaffTraining.track == track, StaffTraining.step == step))
    if step == "done" and done:
        p = progress(db, user)["tracks"][track]
        if p["done"] < p["total"]:
            raise NewsroomError("أكمل كل خطوات المسار أولًا.")
    if done and row is None:
        row = StaffTraining(user_id=user.id, track=track, step=step, by=actor.id, done_at=utcnow(),
                            cert_no=f"T-{utcnow():%Y}-{secrets.token_hex(3).upper()}" if step == "done" else "")
        db.add(row)
    elif not done and row is not None:
        db.delete(row)
    record(db, actor, "training.staff", "user", str(user.id), None, {"track": track, "step": step, "done": done})
    db.flush()
    return progress(db, user)


def team_table(db: Session):
    from marsad.core.exports import Table

    rows = []
    marks = db.scalars(select(StaffTraining).where(StaffTraining.step == "done").order_by(StaffTraining.done_at)).all()
    who = names(db, {m.user_id for m in marks} | {m.by for m in marks})
    for m in marks:
        rows.append({"name": who.get(m.user_id, ""), "track": TRACKS.get(m.track, {}).get("title", m.track),
                     "at": m.done_at, "cert": m.cert_no, "by": who.get(m.by, "")})
    return Table("سجل تدريب الفريق", [("name", "الموظف"), ("track", "المسار"), ("at", "تاريخ الإتمام"), ("cert", "رقم الشهادة"),
                                       ("by", "أكّده")], rows, {"note": "داخلي: من أتمّ تدريبنا على منهجيتنا، دون أي بيانات شخصية أخرى."})


def overview(db: Session) -> dict:
    users = db.scalars(select(User).where(User.is_active.is_(True)).order_by(User.full_name)).all()
    return {"tracks": {k: {"title": t["title"], "steps": [{"key": a, "title": b} for a, b in t["steps"]]} for k, t in TRACKS.items()},
            "probation": probation(db), "people": [progress(db, u) for u in users]}
