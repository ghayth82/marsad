"""التنبيهات والتقارير والرئيسية والتدريب (الشاشة 14)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from marsad.core.arabic import tz_ar
from marsad.api.deps import current_user, require
from marsad.audit import record
from marsad.db import get_db
from marsad.engines.prompts import EVIDENCE_GRADES, VERDICT_LABELS
from marsad.models import User
from marsad.models.reports import Exercise, Report, Submission
from marsad.rbac.service import effective_permissions, set_setting
from marsad.reports import alerts, core, training

router = APIRouter(prefix="/api", tags=["reports"])


# ---------- الرئيسية ----------

@router.get("/dashboard")
def dashboard(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return core.dashboard(db, user)


# ---------- التنبيهات ----------

@router.get("/alerts/telegram")
def telegram_status(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return {**alerts.bot_info(db), "linked": alerts.chat_of(db, user) is not None}


class BotIn(BaseModel):
    token: str | None = None


@router.put("/alerts/telegram/bot")
def set_bot(body: BotIn, user: User = Depends(require("system.manage")), db: Session = Depends(get_db)):
    try:
        r = alerts.set_bot(db, body.token, user)
    except ValueError as e:
        raise HTTPException(422, str(e)) from None
    record(db, user, "alerts.bot", "telegram", r.get("bot") or "", after={"bot": r.get("bot")})
    db.commit()
    return r


@router.post("/alerts/telegram/link")
def link(user: User = Depends(current_user), db: Session = Depends(get_db)):
    if not alerts.bot_info(db)["configured"]:
        raise HTTPException(422, "لم يُضف بوت تيليغرام بعد. يضيفه المدير من الإدارة ← التخزين والإعدادات.")
    r = alerts.link_code(db, user)
    db.commit()
    return r


@router.post("/alerts/telegram/check")
def check(user: User = Depends(current_user), db: Session = Depends(get_db)):
    try:
        r = alerts.check_link(db, user)
    except ValueError as e:
        raise HTTPException(422, str(e)) from None
    if r["linked"]:
        # من ربط حسابه يريد التنبيهات على تيليغرام: نضيف القناة إلى تفضيلاته
        from marsad.preferences import effective_preferences, update_preferences

        p = effective_preferences(db, user)
        ch = list(dict.fromkeys([*(p.get("alerts") or {}).get("channels", []), "telegram"]))
        update_preferences(db, user, {"alerts": {**(p.get("alerts") or {}), "channels": ch}})
    db.commit()
    return r


@router.delete("/alerts/telegram/link")
def unlink(user: User = Depends(current_user), db: Session = Depends(get_db)):
    alerts.unlink(db, user)
    db.commit()
    return {"ok": True}


@router.post("/alerts/test")
def test_alert(user: User = Depends(current_user), db: Session = Depends(get_db)):
    from marsad.models.engines import Notification

    db.add(Notification(kind="follow", text="تنبيه تجريبي من «مرصد التحقق»: القناة تعمل.", user_id=user.id))
    db.flush()
    r = alerts.dispatch(db)
    db.commit()
    return r


# ---------- التقارير ----------

def _report(r: Report, db: Session, user: User, full: bool = False) -> dict:
    from zoneinfo import ZoneInfo

    tz = ZoneInfo(core.schedule(db)["tz"])
    d = {"id": r.id, "kind": r.kind, "local_date": r.local_date, "created_at": r.created_at.isoformat(), "auto": r.auto,
         "title": f"{core.report_title(r)} · {core.report_when(r, tz)}", "summary": core.summary_text(r.content)}
    if full:
        c = dict(r.content)
        if "engines.manage" not in effective_permissions(user):
            c.pop("engine_cost_usd", None)  # كلفة المحركات لمن يديرها فقط
        pend = core.live_pending(db, user)
        if pend is None:
            c.pop("pending", None)
        else:
            c["pending"] = pend
        c["sources_line"] = core.sources_line(c["sources"])
        d["content"] = c
    return d


@router.get("/reports")
def reports(user: User = Depends(require("monitor.view")), db: Session = Depends(get_db)):
    sc = core.schedule(db)
    return {"schedule": {**sc, "tz_label": tz_ar(sc.get("tz"))},
            "rows": [_report(r, db, user) for r in db.scalars(select(Report).order_by(Report.id.desc()).limit(60))]}


class CustomIn(BaseModel):
    start: str
    end: str


@router.post("/reports/custom")
def generate_custom(body: CustomIn, user: User = Depends(require("monitor.view")), db: Session = Depends(get_db)):
    """تقرير لفترة يختارها المستخدم (بالأيام المحلية، والنهاية حتى آخر اليوم)."""
    from datetime import datetime, time, timedelta
    from zoneinfo import ZoneInfo

    from marsad.db import utcnow

    tz = ZoneInfo(core.schedule(db)["tz"])
    try:
        s = datetime.combine(datetime.fromisoformat(body.start[:10]).date(), time.min, tz)
        e = datetime.combine(datetime.fromisoformat(body.end[:10]).date(), time.min, tz) + timedelta(days=1)
    except ValueError:
        raise HTTPException(422, "التاريخ بصيغة 2026-12-01") from None
    e = min(e, utcnow())
    if e <= s:
        raise HTTPException(422, "تاريخ النهاية قبل تاريخ البداية")
    if e - s > timedelta(days=366):
        raise HTTPException(422, "الفترة سنة على الأكثر")
    r = core.generate(db, "custom", user, now=e, since=s)
    db.commit()
    return _report(r, db, user, True)


@router.post("/reports/{kind}")
def generate(kind: str, user: User = Depends(require("monitor.view")), db: Session = Depends(get_db)):
    if kind not in ("morning", "weekly"):
        raise HTTPException(404, "نوع غير معروف")
    r = core.generate(db, kind, user)
    db.commit()
    return _report(r, db, user, True)


@router.get("/reports/{rid}")
def report(rid: int, user: User = Depends(require("monitor.view")), db: Session = Depends(get_db)):
    r = db.get(Report, rid)
    if r is None:
        raise HTTPException(404, "غير موجود")
    return _report(r, db, user, True)


@router.get("/reports/{rid}/print")
def print_report(rid: int, auto: bool = False, user: User = Depends(require("monitor.view")), db: Session = Depends(get_db)):
    from marsad.core.exports import PRINT_CSP

    r = db.get(Report, rid)
    if r is None:
        raise HTTPException(404, "غير موجود")
    return HTMLResponse(core.report_html(r, db, user, auto), headers={"Content-Security-Policy": PRINT_CSP})


class ScheduleIn(BaseModel):
    morning: str = "07:00"
    weekly_day: int = 0
    weekly: str = "08:00"
    enabled: bool = True


@router.put("/reports-schedule")
def set_schedule(body: ScheduleIn, user: User = Depends(require("system.manage")), db: Session = Depends(get_db)):
    import re

    if not (re.fullmatch(r"\d{2}:\d{2}", body.morning) and re.fullmatch(r"\d{2}:\d{2}", body.weekly) and 0 <= body.weekly_day <= 6):
        raise HTTPException(422, "الوقت بصيغة 07:00 واليوم من 0 (الاثنين) إلى 6")
    set_setting(db, core.SCHEDULE_KEY, {**core.schedule(db), **body.model_dump()}, user)
    db.commit()
    return core.schedule(db)


# ---------- التدريب ----------

def _trainer(user: User) -> bool:
    return "training.manage" in effective_permissions(user)


def _participant(user: User = Depends(current_user)) -> User:
    if not ({"training.participate", "training.manage"} & effective_permissions(user)):
        raise HTTPException(403, "لا تملك صلاحية لهذه الصفحة. اطلبها من المدير.")
    return user


def _ex(e: Exercise, show_answer: bool, hints: int = 0) -> dict:
    """المادة كما انتشرت، والأدلة التي كشفها الطالب تلميحًا (كل دليل يخصم 5 من 100)؛ كلها بعد الإجابة."""
    text, ev = training.split_material(e.material)
    k = len(ev) if show_answer else min(hints, len(ev))
    d = {"id": e.id, "title": e.title, "level": e.level, "instructions": e.instructions,
         "material": {**(e.material or {}), "text": text, "evidence": ev[:k]}, "evidence_total": len(ev), "evidence_hidden": len(ev) - k,
         "hints": hints, "hint_cost": training.HINT_COST, "published": e.published, "labels": VERDICT_LABELS, "grades": EVIDENCE_GRADES}
    if show_answer:
        d["answer"] = e.answer
    return d


def _sub(s: Submission) -> dict:
    return {"id": s.id, "exercise_id": s.exercise_id, "user_id": s.user_id, "attempt": s.attempt, "response": s.response, "score": s.score,
            "final_score": training.final_score(s), "feedback": s.feedback, "trainer_score": s.trainer_score, "trainer_note": s.trainer_note,
            "created_at": s.created_at.isoformat()}


@router.get("/training")
def exercises(user: User = Depends(_participant), db: Session = Depends(get_db)):
    if training.seed(db):
        db.commit()
    trainer = _trainer(user)
    stmt = select(Exercise).order_by(Exercise.id)
    if not trainer:  # تمارين الصفوف (الواجبات والتحدي) لا تظهر هنا فلا يُرى حلّها قبل التسليم
        stmt = stmt.where(Exercise.published.is_(True), Exercise.scope == "open")
    mine = {}
    for s in db.scalars(select(Submission).where(Submission.user_id == user.id).order_by(Submission.id)):
        mine[s.exercise_id] = training.final_score(s)
    return [{"id": e.id, "title": e.title, "level": e.level, "published": e.published, "scope": e.scope, "my_score": mine.get(e.id)}
            for e in db.scalars(stmt)]


@router.get("/training/{eid}")
def exercise(eid: int, user: User = Depends(_participant), db: Session = Depends(get_db)):
    e = db.get(Exercise, eid)
    if e is None or ((not e.published or e.scope != "open") and not _trainer(user)):
        raise HTTPException(404, "غير موجود")
    subs = list(db.scalars(select(Submission).where(Submission.exercise_id == eid, Submission.user_id == user.id).order_by(Submission.id)))
    # الحل النموذجي بعد أول إجابة فقط (وللمدرّب دائمًا)
    return {**_ex(e, _trainer(user) or bool(subs), training.hints_used(db, user.id, e.id, "practice")), "submissions": [_sub(s) for s in subs]}


@router.post("/training/{eid}/hint")
def hint(eid: int, user: User = Depends(_participant), db: Session = Depends(get_db)):
    """يكشف الطالب الدليل التالي قبل أن يجيب (يخصم 5 من 100 في أول محاولة)."""
    e = db.get(Exercise, eid)
    if e is None or not e.published or (e.scope != "open" and not _trainer(user)):
        raise HTTPException(404, "غير موجود")
    if db.scalar(select(Submission.id).where(Submission.exercise_id == eid, Submission.user_id == user.id).limit(1)):
        raise HTTPException(422, "أجبت عن هذا التمرين؛ الأدلة كلها ظاهرة مع الحل النموذجي.")
    n, _ev = training.open_hint(db, user.id, e, "practice")
    db.commit()
    return _ex(e, False, n)


class AnswerIn(BaseModel):
    label: str
    grade: str
    reasoning: str = ""


@router.post("/training/{eid}/submit")
def submit(eid: int, body: AnswerIn, user: User = Depends(_participant), db: Session = Depends(get_db)):
    e = db.get(Exercise, eid)
    if e is None or not e.published or (e.scope != "open" and not _trainer(user)):
        raise HTTPException(404, "غير موجود")
    from marsad.classroom.core import challenge_hold

    if not _trainer(user) and challenge_hold(db, user, e.id):
        raise HTTPException(422, "هذا التمرين تحدي الأسبوع في صفك. أجب عنه في «تحدي الأسبوع» أولًا، ثم حلّه هنا ويظهر حله النموذجي.")
    s = training.submit(db, user, e, body.model_dump())
    db.commit()
    return {"submission": _sub(s), "answer": e.answer}


class ExerciseIn(BaseModel):
    title: str
    level: str = "مبتدئ"
    instructions: str = ""
    material: dict = {}
    answer: dict
    published: bool = True


@router.post("/training")
def create_exercise(body: ExerciseIn, user: User = Depends(require("training.manage")), db: Session = Depends(get_db)):
    try:
        ans = training.validate_answer(body.answer)
    except ValueError as e:
        raise HTTPException(422, str(e)) from None
    if not body.title.strip():
        raise HTTPException(422, "اكتب عنوان التمرين")
    e = Exercise(title=body.title.strip(), level=body.level, instructions=body.instructions, material=body.material, answer=ans,
                 published=body.published, created_by=user.id)
    db.add(e)
    db.commit()
    return _ex(e, True)


@router.get("/training/{eid}/submissions")
def all_submissions(eid: int, _: User = Depends(require("training.manage")), db: Session = Depends(get_db)):
    users = {u.id: u.full_name or u.email for u in db.scalars(select(User))}
    return [{**_sub(s), "user": users.get(s.user_id)} for s in db.scalars(select(Submission).where(Submission.exercise_id == eid).order_by(Submission.id.desc()))]


class RegradeIn(BaseModel):
    score: float
    note: str = ""


@router.post("/training/submissions/{sid}/grade")
def regrade(sid: int, body: RegradeIn, user: User = Depends(require("training.manage")), db: Session = Depends(get_db)):
    s = db.get(Submission, sid)
    if s is None:
        raise HTTPException(404, "غير موجود")
    if not 0 <= body.score <= 100:
        raise HTTPException(422, "الدرجة من 0 إلى 100")
    before = {"score": training.final_score(s)}
    s.trainer_score, s.trainer_note = body.score, body.note.strip()
    record(db, user, "training.grade", "submission", s.id, before=before, after={"score": body.score})
    db.commit()
    return _sub(s)
