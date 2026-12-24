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
AUTO_KINDS = ("verdict", "evidence", "steps")
# «حقق بنفسك»: خطوات يقوم بها الطالب بأدوات حقيقية على نسخة تدريبية، ويكتب ما وجده في كل خطوة
INVESTIGATE_STEPS = {
    "reverse": {"title": "ابحث عن الصورة بحثًا عكسيًا", "how": "افتح محركات البحث بالصور من الروابط، واكتب أقدم ظهور وجدته وتاريخه."},
    "metadata": {"title": "اقرأ بيانات الصورة (EXIF)", "how": "اكشف بيانات الملف من «افحص البيانات»، واكتب ما يدل عليه تاريخ الالتقاط والجهاز."},
    "sun": {"title": "احسب الشمس والظل", "how": "أدخل المكان والوقت المدّعى وطول الظل، واكتب هل يتفق الظل مع الوقت."},
    "source": {"title": "اقرأ جانبيًا عن الناشر", "how": "ابحث عن الصفحة أو الموقع في تبويب جديد، واكتب من يقف وراءه."},
    "official": {"title": "ارجع إلى المصدر الرسمي", "how": "ابحث في حسابات الجهة الرسمية وبياناتها، واكتب ما وجدته."},
}
MIN_STEP_WORDS = 4
DEFAULT_RUBRIC = [
    {"key": "verdict", "name": "صحة الحكم", "max": 40, "auto": "verdict"},
    {"key": "evidence", "name": "درجة الدليل", "max": 20, "auto": "evidence"},
    {"key": "reasoning", "name": "التعليل", "max": 40, "auto": None},
]


# معايير بديلة جاهزة: مبادئ الشبكة الدولية لتقصي الحقائق (الحياد، شفافية المصادر، شفافية المنهج، التصحيح)
RUBRIC_TEMPLATES = {
    "default": {"name": "الحكم والدليل والتعليل", "rubric": DEFAULT_RUBRIC},
    "ifcn": {"name": "مبادئ التحقق المهني (الحياد والشفافية والتصحيح)", "rubric": [
        {"key": "verdict", "name": "صحة الحكم", "max": 30, "auto": "verdict"},
        {"key": "evidence", "name": "درجة الدليل", "max": 15, "auto": "evidence"},
        {"key": "sources", "name": "شفافية المصادر: ذكر كل مصدر وكيف يصل إليه القارئ", "max": 20, "auto": None},
        {"key": "method", "name": "شفافية المنهج: الخطوات التي اتُّبعت بالترتيب", "max": 15, "auto": None},
        {"key": "fair", "name": "الحياد: عرض رواية صاحب الشأن دون انحياز", "max": 10, "auto": None},
        {"key": "correct", "name": "الاستعداد للتصحيح: ما الذي يغيّر الحكم لو ظهر", "max": 10, "auto": None},
    ]},
}
HINT_PCT = 5  # ٪ من درجة التمرين عن كل دليل يكشفه الطالب تلميحًا قبل أن يجيب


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


def is_staff(user: User) -> bool:
    """حساب له صلاحيات غير التدريب (صحفي، محرر، مدرّس، مدير): يدخل الصف «مراقبًا» لا متدرّبًا يُصحَّح."""
    return bool(effective_permissions(user) - {"training.participate"})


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
        db.add(ClassMember(class_id=c.id, user_id=user.id, role="observer" if is_staff(user) else "student"))
        db.flush()
    return c


def add_member(db: Session, c: TrainingClass, user: User) -> bool:
    if member(db, c, user) is not None:
        return False
    db.add(ClassMember(class_id=c.id, user_id=user.id, role="observer" if is_staff(user) else "student"))
    db.flush()
    return True


ROLES_AR = {"student": "متدرّب", "observer": "مراقب"}


def members(db: Session, c: TrainingClass, role: str | None = "student") -> list[tuple[ClassMember, User]]:
    """أعضاء الصف. الافتراضي المتدرّبون وحدهم (الدرجات والتحدي والتنبيهات)؛ role=None للجميع ومعهم المراقبون."""
    q = select(ClassMember, User).join(User, User.id == ClassMember.user_id).where(ClassMember.class_id == c.id)
    if role:
        q = q.where(ClassMember.role == role)
    rows = db.execute(q.order_by(User.full_name, User.email)).all()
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
    """التصحيح الآلي: الحكم الصحيح كاملًا، والحكم المجاور («صحيح جزئيًا» و«مضلل») نصفه؛ ودرجة الدليل كاملة أو صفر."""
    from marsad.classroom.glossary import verdict_credit

    ans = ex.answer or {}
    out = {}
    for r in rubric:
        if r["auto"] == "verdict":
            out[r["key"]] = round(r["max"] * verdict_credit(response.get("label"), ans.get("label")), 2)
        elif r["auto"] == "evidence":
            out[r["key"]] = r["max"] if response.get("grade") == ans.get("grade") else 0
        elif r["auto"] == "steps":
            out[r["key"]] = round(r["max"] * steps_share(ex, response.get("steps") or {}), 2)
    return out


def investigate_steps(ex: Exercise) -> list[str]:
    return [k for k in ((ex.meta or {}).get("investigate") or []) if k in INVESTIGATE_STEPS]


def clean_steps(ex: Exercise, steps) -> dict | None:
    """ما سجّله الطالب في كل خطوة من «حقق بنفسك»: {مفتاح الخطوة: {"finding", "link"}}. None إن لم يكن التمرين من هذا النوع."""
    from marsad.text import clean_input

    keys = investigate_steps(ex)
    if not keys:
        return None
    out = {}
    for k in keys:
        x = (steps or {}).get(k) if isinstance(steps, dict) else None
        if isinstance(x, dict):
            f = clean_input(x.get("finding", ""), multiline=True)[:2000]
            link = clean_input(x.get("link", ""))[:500]
            if f or link:
                out[k] = {"finding": f, "link": link if link.startswith(("http://", "https://")) else ""}
    return out


def steps_share(ex: Exercise, steps: dict) -> float:
    """نسبة الخطوات المطلوبة التي سجّل الطالب فيها ما وجده (أربع كلمات على الأقل)."""
    keys = investigate_steps(ex)
    if not keys:
        return 0.0
    done = sum(1 for k in keys if len(((steps or {}).get(k) or {}).get("finding", "").split()) >= MIN_STEP_WORDS)
    return done / len(keys)


def manual_keys(rubric: list[dict]) -> list[str]:
    return [r["key"] for r in rubric if not r["auto"]]


def hint_penalty(a: AssignmentAnswer, rubric: list[dict]) -> float:
    n = int((a.response or {}).get("hints") or 0)
    return round(rubric_total(rubric) * HINT_PCT / 100 * n, 2) if n else 0.0


def answer_total(a: AssignmentAnswer, rubric: list[dict]) -> float:
    raw = sum(min(float(a.scores.get(r["key"], 0) or 0), r["max"]) for r in rubric)
    return round(max(0.0, raw - hint_penalty(a, rubric)), 2)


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
    if "peer_review" in data:
        a.peer_review = bool(data.get("peer_review"))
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


class PastDue(ClassError):
    """موعد التسليم مضى: يُنبَّه المدرّس قبل النشر (ينشر إن أكّد)."""


def publish_assignment(db: Session, c: TrainingClass, a: Assignment, confirm_past: bool = False) -> int:
    if a.published:
        return 0
    if a.due_at and is_late(a) and not confirm_past:
        from marsad.core.exports import context, fmt_dt

        raise PastDue(f"موعد التسليم ({fmt_dt(a.due_at, context(db).tz)}) مضى، فسيُعدّ كل تسليم متأخرًا. غيّر الموعد، أو انشر كما هو.")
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
    if ans is not None and (a.released or {}).get("solution"):
        raise ClassError("كشف المدرّس الحل النموذجي، فلا تُعدَّل إجابتك بعد رؤيته.")
    if len(reasoning) > 5000:
        raise ClassError("التعليل أطول من 5000 حرف")
    resp = {"label": response["label"], "grade": response["grade"], "reasoning": reasoning}
    hints = training.hints_used(db, user.id, exercise_id, "assignment", a.id)
    if hints:
        resp["hints"] = hints
    steps = clean_steps(ex, response.get("steps"))
    if steps is not None:
        resp["steps"] = steps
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


from marsad.core.arabic import count_ar  # noqa: E402

ASSIGNMENT_FORMS = ("واجب", "واجبان", "واجبات", "واجبًا", False)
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
                counted.append((x["percent"], bool(x.get("unsubmitted"))))
        pending = sum(1 for x in cells.values() if x["status"] in ("pending", "regrade") and x["percent"] is None)
        avg = round(sum(p for p, _u in counted) / len(counted), 1) if counted else None
        # المحتسب كله أصفار عن واجبات لم تُسلَّم وغيرها ينتظر التصحيح: «—» لا «0»، فالمعدل الحقيقي لم يتكوّن بعد
        if counted and pending and all(u for _p, u in counted):
            avg = None
        note = ""
        if avg is None and pending:
            note = f"بانتظار تصحيح {count_ar(pending, ASSIGNMENT_FORMS)}"
        elif counted and len(counted) < len(assignments):
            note = f"{count_ar(len(counted), ASSIGNMENT_FORMS)} محتسب من {len(assignments)}" if len(counted) > 1 else f"واجب واحد محتسب من {len(assignments)}"
        rows.append({"user_id": u.id, "name": name_of(u), "email": u.email, "cells": cells, "average": avg, "average_note": note,
                     "counted": len(counted), "pending": pending})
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
    seen = seen_by_class(db, c)
    fresh = [e for e in candidates if e.id not in used and e.id not in seen] or [e for e in candidates if e.id not in seen] \
        or [e for e in candidates if e.id not in used] or candidates
    rnd = random.Random(int(hashlib.sha256(f"{c.id}:{week}".encode()).hexdigest()[:8], 16))
    ch = WeeklyChallenge(class_id=c.id, week=week, exercise_id=rnd.choice(fresh).id)
    db.add(ch)
    db.flush()
    return ch


def challenge_hold(db: Session, user: User, exercise_id: int) -> bool:
    """التمرين تحدي هذا الأسبوع في صف الطالب ولم يجب عنه بعد: لا يُحل في «التمارين» (حيث يظهر الحل) قبل التحدي."""
    week = current_week(db)
    cids = [m.class_id for m in db.scalars(select(ClassMember).where(ClassMember.user_id == user.id, ClassMember.role == "student"))]
    if not cids:
        return False
    for ch in db.scalars(select(WeeklyChallenge).where(WeeklyChallenge.class_id.in_(cids), WeeklyChallenge.week == week,
                                                      WeeklyChallenge.exercise_id == exercise_id)):
        if db.scalar(select(ChallengeEntry.id).where(ChallengeEntry.challenge_id == ch.id, ChallengeEntry.user_id == user.id)) is None:
            return True
    return False


def seen_by_class(db: Session, c: TrainingClass) -> set[int]:
    """تمارين رآها طلاب الصف: في واجبات الصف (المفتوحة والسابقة)، أو حلّوها في التمارين الحرة."""
    from marsad.models.reports import Submission

    seen: set[int] = set()
    for ids in db.scalars(select(Assignment.exercise_ids).where(Assignment.class_id == c.id, Assignment.published.is_(True))):
        seen.update(int(x) for x in ids or [])
    uids = [u.id for _m, u in members(db, c)]
    if uids:
        seen.update(db.scalars(select(Submission.exercise_id).where(Submission.user_id.in_(uids)).distinct()))
    return seen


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
    hints = training.hints_used(db, user.id, ex.id, "challenge", ch.id)
    if hints:
        resp["hints"] = hints
    score, _fb = training.grade(ex, resp, hints)
    e = ChallengeEntry(challenge_id=ch.id, user_id=user.id, response=resp, score=score)
    db.add(e)
    db.flush()
    return e


def leaderboard(db: Session, ch: WeeklyChallenge, viewer: User, limit: int = 20) -> list[dict]:
    """داخل الصف وحده. الاسم يظهر لمن اختار ذلك؛ غيره «مشارك»."""
    ms = list(db.scalars(select(ClassMember).where(ClassMember.class_id == ch.class_id, ClassMember.role == "student")))
    shown = {m.user_id: m.show_name for m in ms}
    rows = db.execute(select(ChallengeEntry, User).join(User, User.id == ChallengeEntry.user_id)
                      .where(ChallengeEntry.challenge_id == ch.id, ChallengeEntry.user_id.in_(list(shown) or [0]))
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
            lines.append(t)
    # المادة كما انتشرت وحدها؛ ما وجده الفريق أدلة منفصلة يكشفها المدرّس خطوة بعد خطوة أو يكشفها الطالب تلميحًا بنقاط
    explanation = anon(v.explanation)
    conclusive = [anon(x.title) for x in ev if x.is_conclusive and x.title]
    summary = ("\n\nأقوى الأدلة: " + "؛ ".join(conclusive)) if conclusive else ""
    key_points = key_points_for(ev, v)
    ex = Exercise(title=("حالة: " + short_title(text))[:300], level="متوسط",
                  instructions="ادّعاء تداوله الناس فعلًا، بعد حذف أسماء الأشخاص العاديين والأرقام الخاصة. اقرأ المادة كما انتشرت، "
                               "واكشف الأدلة حين تحتاجها (كل دليل تكشفه بنفسك يكلّف نقاطًا)، ثم احكم واختر درجة الدليل واكتب تعليلك.",
                  material={"text": text, "evidence": lines}, published=False, scope="class", created_by=user.id,
                  answer={"label": v.label, "grade": v.evidence_grade, "key_points": key_points,
                          "explanation": (explanation + summary).strip()},
                  meta={"origin": "claim", "claim_id": claim.id, "replaced": anon.counts, "reviewed": False})
    db.add(ex)
    db.flush()
    return ex


# مفاهيم التحقق: (عبارة تظهر للطالب والمدرّس، البدائل التي تُقبل في التعليل، ما يدل عليها في الأدلة)
# البدائل عبارات بإملائها العادي (يُوحَّد الإملاء عند المطابقة)، لا جذوع عامة مثل «تاريخ» و«سابق» و«رسمي» وحدها.
CONCEPTS = [
    ("الرجوع إلى المصدر الرسمي", "مصدر رسمي|بيان رسمي|البيان|الناطق باسم|المتحدث باسم|نفت الوزارة|نفى|نفت|نفي رسمي|تكذيب",
     r"بيان|رسمي|الناطق|المتحدث|نفى|نفت|ينفي|تنفي|official"),
    ("التواصل المباشر مع صاحب الشأن", "تواصلنا|تواصلت|اتصلنا|اتصلت|سألنا|سألت|راسلنا|راسلت|طلبنا تعليقًا|مقابلة",
     r"تواصل|اتصل|اتصال|هاتف|سألنا|راسلنا"),
    ("البحث العكسي عن الصورة", "بحث عكسي|البحث بالصور|محرك البحث بالصور|أقدم نسخة|نسخة أقدم",
     r"عكسي|البحث بالصور"),
    ("التحقق من تاريخ المادة الأصلي", "منشورة من قبل|نشرت من قبل|نسخة أقدم|صورة قديمة|فيديو قديم|في الأرشيف|تاريخ النشر|أول نشر|إعادة نشر|قبل سنوات",
     r"قديم|عام \d{4}|أرشيف|ارشيف|سابق|بتاريخ"),
    ("التحقق من المكان", "مكان آخر|بلد آخر|ليست في|ليس في|موقع التصوير|الموقع الجغرافي|الخريطة|اللافتات",
     r"مكان آخر|مكان اخر|من جبال|ليست في|ليس في|الموقع الجغرافي|خريطة"),
    ("لا أثر للخبر في المصادر الموثوقة", "لا أثر|لم ينشر|لم تنشره|لا يوجد في|غياب التغطية|لم يرد في|لا مصدر موثوق",
     r"لا أثر|لا اثر|لم ينشر|لم تنشر|لا يوجد|لم يرد"),
    ("مقارنة الرقم بالمصدر الأصلي", "الرقم الرسمي|الإحصاءات|دائرة الإحصاءات|الأرقام الرسمية|النسبة الحقيقية|البيانات الرسمية",
     r"رقم|نسبة|إحصاء|احصاء|بيانات|٪|%"),
    ("فحص الحساب الناشر", "الحساب الناشر|حساب مجهول|حساب جديد|حسابات حديثة|سجل الحساب|صاحب الصفحة",
     r"حساب|الإشاعات|الاشاعات|مجهول"),
    ("جمع تصريح قديم أو مقتطع مع سياق جديد", "خارج السياق|سياق آخر|مقتطع|مقطوع|اقتطاع|خلط بين",
     r"سياق|مقتطع|جمعت|خلط"),
]


def key_points_for(evidence: list, verdict) -> list[str]:
    """نقاط التعليل الأساسية بمفاهيم التحقق التي تدل عليها الأدلة والشرح (لا بكلمات من عناوين الأدلة تحمل أسماء).
    كل نقطة «العبارة|بدائل…» فيُقبل تعليل الطالب إن ذكر المعنى بأي منها."""
    import re

    blob = " ".join([verdict.explanation or "", *[f"{x.kind} {x.title or ''} {x.note or ''}" for x in evidence]])
    out = [f"{name}|{alts}" for name, alts, sig in CONCEPTS if re.search(sig, blob, re.I)]
    if not out:
        out = ["ذكر الدليل الذي بُني عليه الحكم|الدليل|المصدر|وجدنا|وجدت"]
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
