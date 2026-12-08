"""الصفوف الدراسية: الانضمام برمز، الواجبات بمعايير تصحيح، الدرجات، والتحدي الأسبوعي، ونسخ حالة معتمدة إلى التدريب.

بيئة التدريب منفصلة عن العمل الحقيقي: التمارين في جدولها، والتنبيهات هنا شخصية لأعضاء الصف وحدهم،
ولا شيء منها يدخل البحث أو التقارير أو الإحصاءات أو تقييم المواقع.
"""

from __future__ import annotations

import hashlib
import random
import secrets
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from marsad.db import utcnow
from marsad.engines.prompts import EVIDENCE_GRADES, VERDICT_LABELS
from marsad.models import User
from marsad.models.classroom import (
    Assignment, AssignmentAnswer, ChallengeEntry, ClassMember, TrainingClass, WeeklyChallenge,
)
from marsad.models.engines import Notification
from marsad.models.reports import Exercise
from marsad.rbac.service import effective_permissions
from marsad.reports import training

CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # دون 0/O و1/I حتى لا يلتبس الرمز عند نقله
CODE_LEN = 6
AUTO_KINDS = ("verdict", "evidence")
DEFAULT_RUBRIC = [
    {"key": "verdict", "name": "صحة الحكم", "max": 40, "auto": "verdict"},
    {"key": "evidence", "name": "درجة الدليل", "max": 20, "auto": "evidence"},
    {"key": "reasoning", "name": "التعليل", "max": 40, "auto": None},
]


class ClassError(ValueError):
    """رسالة تُعرض للمستخدم كما هي."""


class Forbidden(ClassError):
    pass


# ---------- الصلاحيات ----------

def is_admin(user: User) -> bool:
    return "users.manage" in effective_permissions(user)


def can_teach(user: User) -> bool:
    return "classes.teach" in effective_permissions(user)


def is_student(user: User) -> bool:
    return bool({"training.participate", "training.manage"} & effective_permissions(user))


def teaches(user: User, c: TrainingClass) -> bool:
    return (c.teacher_id == user.id and can_teach(user)) or is_admin(user)


def member(db: Session, c: TrainingClass, user: User) -> ClassMember | None:
    return db.scalar(select(ClassMember).where(ClassMember.class_id == c.id, ClassMember.user_id == user.id))


def require_teacher(user: User, c: TrainingClass) -> None:
    if not teaches(user, c):
        raise Forbidden("هذا الصف لمدرّسه فقط.")


def require_access(db: Session, user: User, c: TrainingClass) -> bool:
    """يرجع True للمدرّس، وFalse للطالب العضو، ويرفض غيرهما."""
    if teaches(user, c):
        return True
    if member(db, c, user) is None:
        raise Forbidden("هذا الصف ليس من صفوفك. صفوفك في صفحة «صفوفي».")
    return False


# ---------- الصف والرمز ----------

def normalize_code(code: str) -> str:
    return "".join(ch for ch in (code or "").upper() if ch.isalnum())


def new_code(db: Session) -> str:
    for _ in range(50):
        code = "".join(secrets.choice(CODE_ALPHABET) for _ in range(CODE_LEN))
        if db.scalar(select(TrainingClass.id).where(TrainingClass.join_code == code)) is None:
            return code
    raise ClassError("تعذّر إنشاء رمز جديد، أعد المحاولة")


def create_class(db: Session, user: User, name: str) -> TrainingClass:
    from marsad.text import clean_input

    name = clean_input(name)
    if not name:
        raise ClassError("اكتب اسم الصف")
    if len(name) > 200:
        raise ClassError("اسم الصف أطول من 200 حرف")
    c = TrainingClass(name=name, join_code=new_code(db), teacher_id=user.id)
    db.add(c)
    db.flush()
    return c


def join(db: Session, user: User, code: str) -> TrainingClass:
    if not is_student(user):
        raise Forbidden("حسابك لا يملك التدريب. اطلبه من المدير.")
    code = normalize_code(code)
    c = db.scalar(select(TrainingClass).where(TrainingClass.join_code == code)) if code else None
    if c is None or c.archived:
        raise ClassError("الرمز غير صحيح. تأكد منه مع مدرّسك.")
    if c.teacher_id == user.id:
        raise ClassError("أنت مدرّس هذا الصف.")
    if member(db, c, user) is None:
        db.add(ClassMember(class_id=c.id, user_id=user.id))
        db.flush()
    return c


def add_member(db: Session, c: TrainingClass, user: User) -> bool:
    if member(db, c, user) is not None:
        return False
    db.add(ClassMember(class_id=c.id, user_id=user.id))
    db.flush()
    return True


def members(db: Session, c: TrainingClass) -> list[tuple[ClassMember, User]]:
    rows = db.execute(select(ClassMember, User).join(User, User.id == ClassMember.user_id)
                      .where(ClassMember.class_id == c.id).order_by(User.full_name, User.email)).all()
    return [(m, u) for m, u in rows]


def name_of(u: User | None) -> str:
    if u is None:
        return "—"
    return u.full_name or u.email.split("@")[0]


# ---------- معايير التصحيح ----------

def validate_rubric(rubric: list[dict] | None) -> list[dict]:
    if not rubric:
        return [dict(r) for r in DEFAULT_RUBRIC]
    if len(rubric) > 8:
        raise ClassError("ثمانية معايير على الأكثر")
    out, keys, autos = [], set(), set()
    for i, r in enumerate(rubric):
        name = str(r.get("name") or "").strip()
        if not name:
            raise ClassError(f"اكتب اسم المعيار {i + 1}")
        try:
            mx = float(r.get("max"))
        except (TypeError, ValueError):
            raise ClassError(f"الدرجة القصوى للمعيار «{name}» رقم") from None
        if not 0 < mx <= 100:
            raise ClassError(f"الدرجة القصوى للمعيار «{name}» بين 1 و100")
        auto = r.get("auto") or None
        if auto not in (None, *AUTO_KINDS):
            raise ClassError("نوع تصحيح آلي غير معروف")
        if auto and auto in autos:
            raise ClassError("كل معيار آلي يُذكر مرة واحدة")
        if auto:
            autos.add(auto)
        key = str(r.get("key") or "").strip()[:20] or f"c{i + 1}"
        if auto:
            key = auto
        while key in keys:
            key = f"{key}_{i + 1}"
        keys.add(key)
        out.append({"key": key, "name": name[:80], "max": round(mx, 2), "auto": auto})
    return out


def rubric_total(rubric: list[dict]) -> float:
    return sum(r["max"] for r in rubric)


def auto_scores(ex: Exercise, rubric: list[dict], response: dict) -> dict:
    ans = ex.answer or {}
    out = {}
    for r in rubric:
        if r["auto"] == "verdict":
            out[r["key"]] = r["max"] if response.get("label") == ans.get("label") else 0
        elif r["auto"] == "evidence":
            out[r["key"]] = r["max"] if response.get("grade") == ans.get("grade") else 0
    return out


def manual_keys(rubric: list[dict]) -> list[str]:
    return [r["key"] for r in rubric if not r["auto"]]


def answer_total(a: AssignmentAnswer, rubric: list[dict]) -> float:
    return round(sum(min(float(a.scores.get(r["key"], 0) or 0), r["max"]) for r in rubric), 2)


def is_graded(a: AssignmentAnswer, rubric: list[dict]) -> bool:
    return (a.graded_at is not None or not manual_keys(rubric)) and not a.needs_regrade


def scored_part(a: AssignmentAnswer, rubric: list[dict]) -> tuple[float, float]:
    """(الدرجة، الحد) على المعايير التي لها درجة فعلًا: الدرجة السابقة لإجابة تنتظر إعادة التصحيح."""
    got = [r for r in rubric if r["key"] in (a.scores or {})]
    return sum(min(float(a.scores[r["key"]] or 0), r["max"]) for r in got), sum(r["max"] for r in got)


# ---------- الواجبات ----------

def _exercises(db: Session, ids: list[int]) -> list[Exercise]:
    if not ids:
        raise ClassError("اختر تمرينًا واحدًا على الأقل")
    found = {e.id: e for e in db.scalars(select(Exercise).where(Exercise.id.in_(ids)))}
    missing = [i for i in ids if i not in found]
    if missing:
        raise ClassError("بعض التمارين غير موجودة")
    drafts = [found[i].title for i in ids if not found[i].published and (found[i].meta or {}).get("origin") == "claim"
              and not (found[i].meta or {}).get("reviewed")]
    if drafts:
        raise ClassError(f"راجع التمرين «{drafts[0]}» وانشره قبل إضافته إلى واجب")
    return [found[i] for i in ids]


def _due(db: Session, due) -> datetime | None:
    """موعد التسليم: نص أو تاريخ، وإن جاء بلا منطقة زمنية فهو بتوقيت البرنامج. سنة بين 1900 و2100."""
    if due in (None, ""):
        return None
    if isinstance(due, str):
        try:
            due = datetime.fromisoformat(due)
        except ValueError:
            raise ClassError("موعد التسليم غير صحيح. اختره من التقويم.") from None
    if not isinstance(due, datetime) or not 1900 <= due.year <= 2100:
        raise ClassError("موعد التسليم غير صحيح. اختره من التقويم.")
    if due.tzinfo is None:
        from zoneinfo import ZoneInfo

        from marsad.core.exports import context

        tz = context(db).tz
        due = due.replace(tzinfo=ZoneInfo(tz) if isinstance(tz, str) else tz)
    return due


def save_assignment(db: Session, user: User, c: TrainingClass, data: dict, a: Assignment | None = None) -> Assignment:
    from marsad.text import clean_input

    title = clean_input(data.get("title"))
    if not title:
        raise ClassError("اكتب عنوان الواجب")
    ids = list(dict.fromkeys(int(x) for x in data.get("exercise_ids") or []))
    if len(ids) > 30:
        raise ClassError("ثلاثون تمرينًا على الأكثر في الواجب")
    _exercises(db, ids)
    rubric = validate_rubric(data.get("rubric"))
    due = _due(db, data.get("due_at"))  # يُتحقق منه قبل أي تعديل، فلا يُحفظ واجب بموعد معطوب
    if a is None:
        a = Assignment(class_id=c.id, created_by=user.id)
        db.add(a)
    a.title, a.instructions = title[:300], clean_input(data.get("instructions"), multiline=True)[:5000]
    a.exercise_ids, a.due_at = ids, due
    old_rubric = a.rubric or []
    a.rubric = rubric
    db.flush()
    a.regrade_count = rescore(db, a) if old_rubric and old_rubric != rubric else 0
    return a


def rescore(db: Session, a: Assignment) -> int:
    """بعد تعديل المعايير: يُعاد التصحيح الآلي، وتُحذف درجات المعايير المحذوفة، ولا تتجاوز درجة حدّها الجديد.
    الإجابة المصحّحة تبقى مصحّحة ومقفلة (رأى صاحبها الحل النموذجي)؛ إن أُضيف معيار يدوي تُعلَّم «يُعاد التصحيح»
    وتبقى درجتها السابقة ظاهرة حتى يكمل المدرّس تصحيحها. يُرجع عدد الإجابات التي تحتاج إعادة تصحيح."""
    exs = {e.id: e for e in db.scalars(select(Exercise).where(Exercise.id.in_(a.exercise_ids or [0])))}
    keys = {r["key"]: r for r in a.rubric}
    n = 0
    for ans in db.scalars(select(AssignmentAnswer).where(AssignmentAnswer.assignment_id == a.id)):
        scores = {k: min(float(v or 0), keys[k]["max"]) for k, v in (ans.scores or {}).items() if k in keys and not keys[k]["auto"]}
        if ans.exercise_id in exs:
            scores.update(auto_scores(exs[ans.exercise_id], a.rubric, ans.response or {}))
        ans.scores = scores
        if ans.graded_at and any(k not in scores for k in manual_keys(a.rubric)):
            ans.needs_regrade = True
            n += 1
    return n


def graded_count(db: Session, a: Assignment) -> int:
    return len(list(db.scalars(select(AssignmentAnswer.id).where(AssignmentAnswer.assignment_id == a.id,
                                                                 AssignmentAnswer.graded_at.is_not(None)))))


def publish_assignment(db: Session, c: TrainingClass, a: Assignment) -> int:
    if a.published:
        return 0
    a.published = True
    due = ""
    if a.due_at:
        from marsad.core.exports import context, fmt_dt

        due = f"، التسليم {fmt_dt(a.due_at, context(db).tz)}"
    n = 0
    for m, _u in members(db, c):
        db.add(Notification(user_id=m.user_id, kind="class.assignment",
                            text=f"واجب جديد في «{c.name}»: {a.title}{due}\n/training/assignments/{a.id}"))
        n += 1
    db.flush()
    return n


def is_late(a: Assignment, at: datetime | None = None) -> bool:
    if not a.due_at:
        return False
    due = a.due_at if a.due_at.tzinfo else a.due_at.replace(tzinfo=timezone.utc)  # قيم قديمة بلا منطقة: محفوظة بتوقيت UTC
    return (at or utcnow()) > due


def submit_answer(db: Session, user: User, a: Assignment, exercise_id: int, response: dict) -> AssignmentAnswer:
    if exercise_id not in (a.exercise_ids or []):
        raise ClassError("هذا التمرين ليس في الواجب")
    if response.get("label") not in VERDICT_LABELS or response.get("grade") not in EVIDENCE_GRADES:
        raise ClassError("اختر الحكم ودرجة الدليل من القائمة")
    reasoning = (response.get("reasoning") or "").strip()
    if len(reasoning) > 5000:
        raise ClassError("التعليل أطول من 5000 حرف")
    ex = db.get(Exercise, exercise_id)
    if ex is None:
        raise ClassError("التمرين غير موجود")
    ans = db.scalar(select(AssignmentAnswer).where(AssignmentAnswer.assignment_id == a.id, AssignmentAnswer.user_id == user.id,
                                                   AssignmentAnswer.exercise_id == exercise_id))
    if ans is not None and (ans.graded_at is not None or ans.needs_regrade):
        raise ClassError("صُحّحت إجابتك عن هذا التمرين ورأيت الحل النموذجي، فلا تُعدَّل.")
    if ans is not None and is_late(a):
        raise ClassError("انتهى موعد التسليم، فلا تُعدَّل الإجابة بعده.")
    resp = {"label": response["label"], "grade": response["grade"], "reasoning": reasoning}
    now = utcnow()
    if ans is None:
        ans = AssignmentAnswer(assignment_id=a.id, user_id=user.id, exercise_id=exercise_id)
        db.add(ans)
    ans.response, ans.submitted_at, ans.late = resp, now, is_late(a, now)
    ans.scores = auto_scores(ex, a.rubric, resp)
    if not manual_keys(a.rubric):
        ans.graded_at = now  # كل المعايير آلية: صُحّح فورًا
    db.flush()
    return ans


def grade_answer(db: Session, user: User, a: Assignment, ans: AssignmentAnswer, scores: dict, comment: str) -> bool:
    """تصحيح المدرّس يتقدّم على الآلي (له أن يعدّل أي معيار). يُرجع True إن اكتمل تصحيح واجب الطالب الآن."""
    keys = {r["key"]: r for r in a.rubric}
    new = dict(ans.scores or {})
    for k, v in (scores or {}).items():
        if k not in keys:
            raise ClassError("معيار غير معروف")
        try:
            v = float(v)
        except (TypeError, ValueError):
            raise ClassError(f"درجة «{keys[k]['name']}» رقم") from None
        if not 0 <= v <= keys[k]["max"]:
            raise ClassError(f"درجة «{keys[k]['name']}» من 0 إلى {keys[k]['max']:g}")
        new[k] = round(v, 2)
    missing = [keys[k]["name"] for k in manual_keys(a.rubric) if k not in new]
    if missing:
        raise ClassError(f"ضع درجة «{missing[0]}»")
    ans.scores, ans.comment = new, (comment or "").strip()[:3000]
    ans.graded_by, ans.graded_at, ans.needs_regrade = user.id, utcnow(), False
    db.flush()
    mine = list(db.scalars(select(AssignmentAnswer).where(AssignmentAnswer.assignment_id == a.id, AssignmentAnswer.user_id == ans.user_id)))
    done = len(mine) >= len(a.exercise_ids or []) and all(is_graded(x, a.rubric) for x in mine)
    if done:
        c = db.get(TrainingClass, a.class_id)
        db.add(Notification(user_id=ans.user_id, kind="class.graded",
                            text=f"صُحّح واجبك «{a.title}» في «{c.name if c else ''}». الدرجة والملاحظات في صفحة الواجب.\n/training/assignments/{a.id}"))
    return done


def student_result(a: Assignment, answers: list[AssignmentAnswer]) -> dict:
    """نتيجة طالب في واجب: graded (كله مصحّح) | regrade (مصحّح ويُعاد تصحيح بعضه بعد تغيير المعايير، والدرجة السابقة ظاهرة)
    | pending (سلّم وينتظر) | partial (سلّم بعضه) | missing."""
    n = len(a.exercise_ids or [])
    total_max = rubric_total(a.rubric) * n
    late = any(x.late for x in answers)
    if not answers:
        return {"status": "missing", "percent": None, "late": False, "answered": 0, "total": n}
    if len(answers) < n:
        status = "partial"
    elif all(is_graded(x, a.rubric) for x in answers):
        status = "graded"
    elif all(x.graded_at is not None or is_graded(x, a.rubric) for x in answers) and any(x.needs_regrade for x in answers):
        status = "regrade"
    else:
        status = "pending"
    pct = None
    if status == "graded" and total_max:
        pct = round(100 * sum(answer_total(x, a.rubric) for x in answers) / total_max, 1)
    elif status == "regrade":
        got = [scored_part(x, a.rubric) for x in answers]
        mx = sum(m for _g, m in got)
        pct = round(100 * sum(g for g, _m in got) / mx, 1) if mx else None
    return {"status": status, "percent": pct, "late": late, "answered": len(answers), "total": n}


STATUS_AR = {"graded": "مصحّح", "regrade": "يُعاد التصحيح", "pending": "بانتظار التصحيح", "partial": "سلّم بعضه",
             "missing": "لم يسلّم", "zero": "لم يُسلَّم (صفر)"}


def gradebook(db: Session, c: TrainingClass) -> dict:
    """المعدل يحسب الواجب الذي انتهى موعده ولم يُسلَّم صفرًا (ويُكتب «لم يُسلَّم»)، والطلاب مرتّبون بالاسم الظاهر."""
    assignments = list(db.scalars(select(Assignment).where(Assignment.class_id == c.id, Assignment.published.is_(True)).order_by(Assignment.id)))
    ms = members(db, c)
    by = {}
    if assignments:
        for ans in db.scalars(select(AssignmentAnswer).where(AssignmentAnswer.assignment_id.in_([a.id for a in assignments]))):
            by.setdefault((ans.assignment_id, ans.user_id), []).append(ans)
    rows = []
    for m, u in ms:
        cells = {}
        counted = []
        for a in assignments:
            mine = by.get((a.id, u.id), [])
            x = student_result(a, mine)
            if x["percent"] is None and is_late(a) and x["status"] in ("missing", "partial"):
                n = len(a.exercise_ids or [])
                if x["status"] == "missing" or all(is_graded(y, a.rubric) for y in mine):
                    tm = rubric_total(a.rubric) * n
                    x = {**x, "percent": round(100 * sum(answer_total(y, a.rubric) for y in mine) / tm, 1) if tm else 0.0,
                         "status": "zero" if x["status"] == "missing" else x["status"], "unsubmitted": True}
            cells[a.id] = x
            if x["percent"] is not None:
                counted.append(x["percent"])
        rows.append({"user_id": u.id, "name": name_of(u), "email": u.email, "cells": cells,
                     "average": round(sum(counted) / len(counted), 1) if counted else None})
    rows.sort(key=lambda r: (r["name"].casefold(), r["email"]))
    return {"assignments": [{"id": a.id, "title": a.title, "due_at": a.due_at.isoformat() if a.due_at else None} for a in assignments],
            "rows": rows}


# ---------- التحدي الأسبوعي ----------

def week_start(today: date) -> date:
    """الأسبوع يبدأ الأحد (أول أيام العمل في الأردن)."""
    return today - timedelta(days=(today.weekday() + 1) % 7)


def current_week(db: Session) -> str:
    from marsad.core.exports import context

    tz = context(db).tz
    return week_start(utcnow().astimezone(tz).date()).isoformat()


def pool(db: Session) -> list[Exercise]:
    """البيئة التجريبية: كل تمرين منشور (ومنه الحالات المنسوخة بعد مراجعتها)."""
    return list(db.scalars(select(Exercise).where(Exercise.published.is_(True)).order_by(Exercise.id)))


def challenge_pool(db: Session) -> list[Exercise]:
    """للتحدي: تمارين «للصفوف فقط» أولًا، لأن حل التمرين العام يراه الطالب في صفحة التمارين؛ والعامة إن لم يوجد غيرها."""
    exs = pool(db)
    return [e for e in exs if e.scope == "class"] or exs


def challenge_for(db: Session, c: TrainingClass, week: str | None = None) -> WeeklyChallenge | None:
    week = week or current_week(db)
    ch = db.scalar(select(WeeklyChallenge).where(WeeklyChallenge.class_id == c.id, WeeklyChallenge.week == week))
    if ch is not None:
        return ch
    candidates = challenge_pool(db)
    if not candidates:
        return None
    used = set(db.scalars(select(WeeklyChallenge.exercise_id).where(WeeklyChallenge.class_id == c.id)))
    fresh = [e for e in candidates if e.id not in used] or candidates
    rnd = random.Random(int(hashlib.sha256(f"{c.id}:{week}".encode()).hexdigest()[:8], 16))
    ch = WeeklyChallenge(class_id=c.id, week=week, exercise_id=rnd.choice(fresh).id)
    db.add(ch)
    db.flush()
    return ch


def set_challenge(db: Session, user: User, c: TrainingClass, exercise_id: int) -> WeeklyChallenge:
    ex = db.get(Exercise, exercise_id)
    if ex is None or not ex.published:
        raise ClassError("اختر تمرينًا منشورًا")
    week = current_week(db)
    ch = db.scalar(select(WeeklyChallenge).where(WeeklyChallenge.class_id == c.id, WeeklyChallenge.week == week))
    if ch is not None:
        if ch.exercise_id == exercise_id:
            return ch
        if db.scalar(select(ChallengeEntry.id).where(ChallengeEntry.challenge_id == ch.id).limit(1)):
            raise ClassError("بدأ الطلاب حل تحدي هذا الأسبوع، فلا يُغيَّر حتى الأسبوع القادم.")
        ch.exercise_id, ch.chosen_by = exercise_id, user.id
    else:
        ch = WeeklyChallenge(class_id=c.id, week=week, exercise_id=exercise_id, chosen_by=user.id)
        db.add(ch)
    db.flush()
    return ch


def enter_challenge(db: Session, user: User, ch: WeeklyChallenge, response: dict) -> ChallengeEntry:
    if db.scalar(select(ChallengeEntry).where(ChallengeEntry.challenge_id == ch.id, ChallengeEntry.user_id == user.id)):
        raise ClassError("سلّمت إجابتك عن تحدي هذا الأسبوع. محاولة واحدة لكل أسبوع.")
    if response.get("label") not in VERDICT_LABELS or response.get("grade") not in EVIDENCE_GRADES:
        raise ClassError("اختر الحكم ودرجة الدليل من القائمة")
    ex = db.get(Exercise, ch.exercise_id)
    resp = {"label": response["label"], "grade": response["grade"], "reasoning": (response.get("reasoning") or "").strip()[:5000]}
    score, _fb = training.grade(ex, resp)
    e = ChallengeEntry(challenge_id=ch.id, user_id=user.id, response=resp, score=score)
    db.add(e)
    db.flush()
    return e


def leaderboard(db: Session, ch: WeeklyChallenge, viewer: User, limit: int = 20) -> list[dict]:
    """داخل الصف وحده. الاسم يظهر لمن اختار ذلك؛ غيره «مشارك»."""
    shown = {m.user_id: m.show_name for m in db.scalars(select(ClassMember).where(ClassMember.class_id == ch.class_id))}
    rows = db.execute(select(ChallengeEntry, User).join(User, User.id == ChallengeEntry.user_id)
                      .where(ChallengeEntry.challenge_id == ch.id)
                      .order_by(ChallengeEntry.score.desc(), ChallengeEntry.submitted_at)).all()
    out = []
    for rank, (e, u) in enumerate(rows, 1):
        me = u.id == viewer.id
        if rank > limit and not me:
            continue
        out.append({"rank": rank, "name": name_of(u) if shown.get(u.id) else "مشارك", "score": e.score, "me": me})
    return out


# ---------- نسخ حالة معتمدة إلى التدريب ----------

def copy_claim(db: Session, user: User, claim) -> Exercise:
    """تمرين مُجهّل من ادّعاء حكمه معتمد. يبقى مسودة حتى يراجعه مدرّس وينشره."""
    from marsad.claims.core import current_verdict
    from marsad.classroom.anonymize import Anonymizer, collect_names, short_title

    v = current_verdict(claim, approved_only=True)
    if v is None:
        raise ClassError("يُنسخ إلى التدريب ما اعتُمد حكمه فقط.")
    for e in db.scalars(select(Exercise).where(Exercise.meta.is_not(None))):
        if (e.meta or {}).get("claim_id") == claim.id:
            raise ClassError("نُسخت هذه الحالة إلى التدريب من قبل.")
    ev = [x for x in claim.evidence if x.kind != "note" or x.note]
    texts = [claim.text, v.explanation, *[x.title for x in ev], *[x.note for x in ev]]
    extra = [("person", claim.speaker)] if claim.speaker else []
    extra += _linked_entities(db, claim)
    anon = Anonymizer(collect_names(texts, extra))
    text = anon(claim.text)
    lines = []
    for x in ev:
        t = anon(" — ".join(p for p in (x.title, x.note) if p))
        if t:
            lines.append(f"• {t}")
    material = text + ("\n\nما وجده الفريق أثناء التحقق:\n" + "\n".join(lines) if lines else "")
    explanation = anon(v.explanation)
    conclusive = [anon(x.title) for x in ev if x.is_conclusive and x.title]
    summary = ("\n\nأقوى الأدلة: " + "؛ ".join(conclusive)) if conclusive else ""
    key_points = key_points_for(ev, v)
    ex = Exercise(title=("حالة: " + short_title(text))[:300], level="متوسط",
                  instructions="ادّعاء تداوله الناس فعلًا، بعد حذف الأسماء والأرقام الخاصة. اقرأ المادة وما وجده الفريق، ثم احكم واختر درجة الدليل واكتب تعليلك.",
                  material={"text": material}, published=False, scope="class", created_by=user.id,
                  answer={"label": v.label, "grade": v.evidence_grade, "key_points": key_points,
                          "explanation": (explanation + summary).strip()},
                  meta={"origin": "claim", "claim_id": claim.id, "replaced": anon.counts, "reviewed": False})
    db.add(ex)
    db.flush()
    return ex


# مفاهيم التحقق: (عبارة تظهر للطالب والمدرّس، البدائل التي تُقبل في التعليل، ما يدل عليها في الأدلة)
CONCEPTS = [
    ("الرجوع إلى المصدر الرسمي", "مصدر رسمي|المصدر الرسمي|بيان|رسمي|الوزاره|الجهه|الناطق|المتحدث|نفت|نفى|نفي|تكذيب",
     r"بيان|رسمي|الناطق|المتحدث|نفى|نفت|ينفي|تنفي|official"),
    ("التواصل المباشر مع صاحب الشأن", "تواصل|اتصل|اتصال|سالنا|سؤال|هاتف|مقابله|راسلنا",
     r"تواصل|اتصل|اتصال|هاتف|سألنا|راسلنا"),
    ("البحث العكسي عن الصورة", "بحث عكسي|البحث العكسي|عكسي|بحث عن الصوره|محرك البحث بالصور",
     r"عكسي|البحث بالصور"),
    ("التحقق من تاريخ المادة الأصلي", "قديم|قديمه|تاريخ|ارشيف|سابق|منشور من قبل|اعاده نشر",
     r"قديم|عام \d{4}|أرشيف|ارشيف|سابق|بتاريخ"),
    ("التحقق من المكان", "مكان|موقع|خريطه|ليست في|بلد اخر|مكان اخر",
     r"مكان آخر|مكان اخر|من جبال|ليست في|ليس في|الموقع الجغرافي|خريطة"),
    ("لا أثر للخبر في المصادر الموثوقة", "لا اثر|لم ينشر|لا يوجد|غياب|لم يرد|لا مصدر",
     r"لا أثر|لا اثر|لم ينشر|لم تنشر|لا يوجد|لم يرد"),
    ("مقارنة الرقم بالمصدر الأصلي", "رقم|نسبه|احصاء|احصائيه|بيانات|ارقام",
     r"رقم|نسبة|إحصاء|احصاء|بيانات|٪|%"),
    ("فحص الحساب الناشر", "حساب|ناشر|مجهول|الحساب|موثوق|سجل",
     r"حساب|الإشاعات|الاشاعات|مجهول"),
    ("جمع تصريح قديم أو مقتطع مع سياق جديد", "سياق|مقتطع|اقتطاع|جمع|خلط",
     r"سياق|مقتطع|جمعت|خلط"),
]


def key_points_for(evidence: list, verdict) -> list[str]:
    """نقاط التعليل الأساسية بمفاهيم التحقق التي تدل عليها الأدلة والشرح (لا بكلمات من عناوين الأدلة تحمل أسماء).
    كل نقطة «العبارة|بدائل…» فيُقبل تعليل الطالب إن ذكر المعنى بأي منها."""
    import re

    blob = " ".join([verdict.explanation or "", *[f"{x.kind} {x.title or ''} {x.note or ''}" for x in evidence]])
    out = [f"{name}|{alts}" for name, alts, sig in CONCEPTS if re.search(sig, blob, re.I)]
    if not out:
        out = ["ذكر الدليل الذي بُني عليه الحكم|دليل|مصدر|تحقق"]
    return out[:4]


def _linked_entities(db: Session, claim) -> list[tuple[str, str]]:
    """أسماء الأشخاص والجهات التي رُبطت بمواد الادّعاء في التحليل، فتُجهَّل ولو فاتت القواعد."""
    from marsad.models import Entity, EntityMention

    ids = [a.item_id for a in claim.appearances if getattr(a, "item_id", None)]
    if claim.first_item_id:
        ids.append(claim.first_item_id)
    if not ids:
        return []
    rows = db.scalars(select(Entity).join(EntityMention, EntityMention.entity_id == Entity.id)
                      .where(EntityMention.item_id.in_(ids), Entity.kind.in_(("person", "org"))))
    return [(e.kind, e.name) for e in rows]
