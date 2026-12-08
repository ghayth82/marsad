"""الصفوف الدراسية والواجبات والدروس التفاعلية والتحدي الأسبوعي، ونسخ حالة معتمدة إلى التدريب (الفريق ز4).

بيئة التدريب منفصلة: لا يظهر شيء منها في البحث أو التقارير أو الإحصاءات أو تقييم المواقع أو تصدير البيانات الحقيقية.
"""

from __future__ import annotations

from datetime import datetime
from html import escape

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from marsad.api.deps import current_user, require
from marsad.audit import record
from marsad.auth import service as auth
from marsad.classroom import core, lessons
from marsad.classroom.anonymize import leftovers, summary_ar
from marsad.core import exports as ex
from marsad.db import get_db, utcnow
from marsad.engines.prompts import EVIDENCE_GRADES, VERDICT_LABELS
from marsad.models import Role, User
from marsad.models.classroom import Assignment, AssignmentAnswer, ChallengeEntry, ClassMember, TrainingClass, WeeklyChallenge
from marsad.models.reports import Exercise
from marsad.rbac import service as rbac
from marsad.rbac.service import effective_permissions
from marsad.reports import training

router = APIRouter(prefix="/api", tags=["classroom"])


def _fail(e: Exception):
    raise HTTPException(403 if isinstance(e, core.Forbidden) else 422, str(e)) from None


def participant(user: User = Depends(current_user)) -> User:
    if not core.is_student(user):
        raise HTTPException(403, "لا تملك صلاحية لهذه الصفحة. اطلبها من المدير.")
    return user


def _class(db: Session, cid: int) -> TrainingClass:
    c = db.get(TrainingClass, cid)
    if c is None:
        raise HTTPException(404, "الصف غير موجود")
    return c


def _access(db: Session, user: User, c: TrainingClass) -> bool:
    try:
        return core.require_access(db, user, c)
    except core.Forbidden as e:
        raise HTTPException(403, str(e)) from None


def _teacher(user: User, c: TrainingClass) -> None:
    try:
        core.require_teacher(user, c)
    except core.Forbidden as e:
        raise HTTPException(403, str(e)) from None


def _iso(d: datetime | None) -> str | None:
    return d.isoformat() if d else None


def _class_row(db: Session, c: TrainingClass, teacher: bool, viewer: User | None = None) -> dict:
    """is_teacher: يملك أدوات المدرّس في هذا الصف (مدرّسه أو المدير). as_admin: مدير يطّلع على صف غيره."""
    n = len(core.members(db, c))
    as_admin = teacher and viewer is not None and c.teacher_id != viewer.id
    out = {"id": c.id, "name": c.name, "teacher": core.name_of(db.get(User, c.teacher_id) if c.teacher_id else None),
           "students": n, "archived": c.archived, "is_teacher": teacher, "as_admin": as_admin, "created_at": _iso(c.created_at)}
    if teacher and not as_admin:
        out["join_code"] = c.join_code  # رمز الانضمام لمدرّس الصف؛ المدير يطّلع على الصف ولا يوزّع رمزه
    return out


# ---------- الصفوف ----------

@router.get("/classroom/classes")
def my_classes(user: User = Depends(participant), db: Session = Depends(get_db)):
    if core.is_admin(user):
        teaching = list(db.scalars(select(TrainingClass).order_by(TrainingClass.id.desc())))
    else:
        teaching = list(db.scalars(select(TrainingClass).where(TrainingClass.teacher_id == user.id).order_by(TrainingClass.id.desc())))
    enrolled = list(db.scalars(select(TrainingClass).join(ClassMember, ClassMember.class_id == TrainingClass.id)
                               .where(ClassMember.user_id == user.id).order_by(TrainingClass.id.desc())))
    return {"can_teach": core.can_teach(user) or core.is_admin(user),
            "teaching": [_class_row(db, c, True, user) for c in teaching],
            "enrolled": [_class_row(db, c, False) for c in enrolled if c.id not in {t.id for t in teaching}]}


class ClassIn(BaseModel):
    name: str = Field(max_length=200)


@router.post("/classroom/classes")
def create_class(body: ClassIn, user: User = Depends(require("classes.teach")), db: Session = Depends(get_db)):
    try:
        c = core.create_class(db, user, body.name)
    except core.ClassError as e:
        _fail(e)
    record(db, user, "class.create", "class", c.id, None, {"name": c.name})
    db.commit()
    return _class_row(db, c, True)


class ClassUpdate(BaseModel):
    name: str | None = Field(None, max_length=200)
    archived: bool | None = None


@router.put("/classroom/classes/{cid}")
def update_class(cid: int, body: ClassUpdate, user: User = Depends(current_user), db: Session = Depends(get_db)):
    c = _class(db, cid)
    _teacher(user, c)
    if body.name is not None:
        from marsad.text import clean_input

        name = clean_input(body.name)
        if not name:
            raise HTTPException(422, "اكتب اسم الصف")
        c.name = name
    if body.archived is not None:
        c.archived = body.archived
    db.commit()
    return _class_row(db, c, True)


@router.post("/classroom/classes/{cid}/code")
def new_code(cid: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    c = _class(db, cid)
    _teacher(user, c)
    c.join_code = core.new_code(db)
    record(db, user, "class.code", "class", c.id)
    db.commit()
    return {"join_code": c.join_code}


JOIN_TRIES = 10
JOIN_WINDOW = 15 * 60


class JoinIn(BaseModel):
    code: str = Field(max_length=40)


@router.post("/classroom/join")
def join(body: JoinIn, request: Request, user: User = Depends(participant), db: Session = Depends(get_db)):
    """رمز الانضمام قصير، فتُحدّ المحاولات الخاطئة لكل حساب ولكل جهاز (10 كل ربع ساعة) فلا يُخمَّن."""
    from marsad.api.deps import client_ip
    from marsad.auth import throttle

    keys = [("join.user", str(user.id)), ("join.ip", client_ip(request))]
    try:
        for b, k in keys:
            throttle.guard(b, k, JOIN_TRIES if b == "join.user" else JOIN_TRIES * 3, JOIN_WINDOW)
    except throttle.Throttled as e:
        raise HTTPException(429, str(e)) from None
    try:
        c = core.join(db, user, body.code)
    except core.Forbidden as e:
        _fail(e)
    except core.ClassError as e:
        for b, k in keys:
            throttle.miss(b, k)
        _fail(e)
    db.commit()
    return _class_row(db, c, False)


@router.get("/classroom/classes/{cid}")
def class_detail(cid: int, user: User = Depends(participant), db: Session = Depends(get_db)):
    c = _class(db, cid)
    teacher = _access(db, user, c)
    out = _class_row(db, c, teacher, user)
    stmt = select(Assignment).where(Assignment.class_id == c.id).order_by(Assignment.id.desc())
    if not teacher:
        stmt = stmt.where(Assignment.published.is_(True))
    rows = []
    for a in db.scalars(stmt):
        r = {"id": a.id, "title": a.title, "due_at": _iso(a.due_at), "published": a.published, "exercises": len(a.exercise_ids or []),
             "overdue": core.is_late(a)}
        if not teacher:
            mine = list(db.scalars(select(AssignmentAnswer).where(AssignmentAnswer.assignment_id == a.id, AssignmentAnswer.user_id == user.id)))
            r["mine"] = core.student_result(a, mine)
        rows.append(r)
    out["assignments"] = rows
    if teacher:
        out["members"] = [{"user_id": u.id, "name": core.name_of(u), "email": u.email, "joined_at": _iso(m.joined_at),
                           "activated": bool(u.password_hash), "has_name": bool(u.full_name)}
                          for m, u in core.members(db, c)]
    else:
        m = core.member(db, c, user)
        out["show_name"] = bool(m and m.show_name)
    return out


class MeIn(BaseModel):
    show_name: bool


@router.put("/classroom/classes/{cid}/me")
def my_settings(cid: int, body: MeIn, user: User = Depends(participant), db: Session = Depends(get_db)):
    c = _class(db, cid)
    m = core.member(db, c, user)
    if m is None:
        raise HTTPException(403, "لست عضوًا في هذا الصف.")
    m.show_name = body.show_name
    db.commit()
    return {"show_name": m.show_name}


@router.delete("/classroom/classes/{cid}/members/{uid}")
def remove_member(cid: int, uid: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    c = _class(db, cid)
    _teacher(user, c)
    m = db.scalar(select(ClassMember).where(ClassMember.class_id == c.id, ClassMember.user_id == uid))
    if m is None:
        raise HTTPException(404, "ليس عضوًا في الصف")
    db.delete(m)
    record(db, user, "class.member_remove", "class", c.id, {"user_id": uid}, None)
    db.commit()
    return {"ok": True}


class InviteIn(BaseModel):
    email: str = Field(max_length=200)
    full_name: str = Field("", max_length=200)


@router.post("/classroom/classes/{cid}/invite")
def invite(cid: int, body: InviteIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """طالب بالبريد: إن كان له حساب تدريب يُضاف إلى الصف، وإلا يُنشأ له حساب «متدرّب» برابط دعوة يرسله المدرّس بنفسه."""
    c = _class(db, cid)
    _teacher(user, c)
    email = auth.normalize_email(body.email)
    if "@" not in email or "." not in email.split("@")[-1]:
        raise HTTPException(422, "البريد غير صحيح")
    existing = db.scalar(select(User).where(User.email == email))
    if existing is not None:
        if not core.is_student(existing):
            raise HTTPException(409, "لهذا البريد حساب لا يملك التدريب. اطلب من المدير أن يضيف له دور «المتدرّب».")
        added = core.add_member(db, c, existing)
        record(db, user, "class.invite", "class", c.id, None, {"user_id": existing.id, "new_account": False})
        out = {"status": "added" if added else "already", "name": core.name_of(existing), "user_id": existing.id}
        if not existing.password_hash and existing.is_active:
            # لم يفعّل حسابه بعد: رابط جديد يرسله المدرّس بنفسه (ويُبطل الرابط السابق)
            out.update({"status": "added" if added else "reinvite", "invite_token": _student_invite(db, user, existing)})
        db.commit()
        return out
    role = db.scalar(select(Role).where(Role.key == "trainee"))
    if role is None:
        raise HTTPException(422, "دور «المتدرّب» غير موجود. اطلب من المدير إعادته.")
    from marsad.text import clean_input

    student = User(email=email, full_name=clean_input(body.full_name)[:200])
    db.add(student)
    db.flush()
    rbac.assign_role(db, user, student, role)  # دور المتدرّب وحده: المدرّس لا يمنح غيره
    token = _student_invite(db, user, student)
    core.add_member(db, c, student)
    record(db, user, "class.invite", "class", c.id, None, {"user_id": student.id, "new_account": True})
    db.commit()
    # الرابط يُعرض للمدرّس ليرسله بنفسه؛ البرنامج لا يرسل بريدًا باسم أحد
    return {"status": "invited", "invite_token": token, "name": core.name_of(student), "user_id": student.id}


def _student_invite(db: Session, actor: User, student: User) -> str:
    """رابط دعوة لطالب لم يفعّل حسابه. لا يُمنح إلا لحساب يملك دور المتدرّب وحده (فلا يصير المدرّس بابًا لحسابات أخرى)."""
    role = db.scalar(select(Role).where(Role.key == "trainee"))
    allowed = {p.permission for p in role.permissions} if role else set()
    if effective_permissions(student) - allowed:
        raise HTTPException(409, "لهذا الحساب أدوار غير التدريب. اطلب رابط الدعوة من المدير.")
    return auth.create_invite(db, actor, student)


@router.post("/classroom/classes/{cid}/members/{uid}/invite-link")
def member_invite_link(cid: int, uid: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """رابط دعوة جديد لطالب في الصف لم يفعّل حسابه بعد (يُعرض للمدرّس لينسخه ويرسله بنفسه)."""
    c = _class(db, cid)
    _teacher(user, c)
    m = db.scalar(select(ClassMember).where(ClassMember.class_id == c.id, ClassMember.user_id == uid))
    student = db.get(User, uid) if m else None
    if student is None:
        raise HTTPException(404, "ليس عضوًا في الصف")
    if student.password_hash:
        raise HTTPException(422, "فعّل هذا الطالب حسابه من قبل؛ يدخل ببريده وكلمة مروره.")
    if not student.is_active:
        raise HTTPException(422, "هذا الحساب موقوف. اطلب من المدير إعادته.")
    token = _student_invite(db, user, student)
    record(db, user, "class.invite", "class", c.id, None, {"user_id": uid, "new_account": False})
    db.commit()
    return {"invite_token": token, "name": core.name_of(student)}


# ---------- الواجبات ----------

class AssignmentIn(BaseModel):
    title: str = Field(max_length=300)
    instructions: str = Field("", max_length=5000)
    exercise_ids: list[int] = []
    rubric: list[dict] | None = None
    due_at: datetime | None = None


def _assignment(db: Session, aid: int) -> tuple[Assignment, TrainingClass]:
    a = db.get(Assignment, aid)
    if a is None:
        raise HTTPException(404, "الواجب غير موجود")
    return a, db.get(TrainingClass, a.class_id)


def _a_row(a: Assignment, db: Session | None = None) -> dict:
    extra = {"graded_count": core.graded_count(db, a)} if db is not None else {}
    return {**extra, "id": a.id, "class_id": a.class_id, "title": a.title, "instructions": a.instructions, "exercise_ids": a.exercise_ids,
            "rubric": a.rubric, "due_at": _iso(a.due_at), "published": a.published, "overdue": core.is_late(a),
            "rubric_total": core.rubric_total(a.rubric or [])}


@router.post("/classroom/classes/{cid}/assignments")
def create_assignment(cid: int, body: AssignmentIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    c = _class(db, cid)
    _teacher(user, c)
    try:
        a = core.save_assignment(db, user, c, body.model_dump())
    except core.ClassError as e:
        _fail(e)
    db.commit()
    return _a_row(a)


@router.put("/classroom/assignments/{aid}")
def update_assignment(aid: int, body: AssignmentIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    a, c = _assignment(db, aid)
    _teacher(user, c)
    try:
        core.save_assignment(db, user, c, body.model_dump(), a)
    except core.ClassError as e:
        _fail(e)
    db.commit()
    return {**_a_row(a, db), "regrade": getattr(a, "regrade_count", 0)}


@router.post("/classroom/assignments/{aid}/publish")
def publish_assignment(aid: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    a, c = _assignment(db, aid)
    _teacher(user, c)
    n = core.publish_assignment(db, c, a)
    record(db, user, "assignment.publish", "assignment", a.id, None, {"notified": n})
    db.commit()
    return {**_a_row(a), "notified": n}


def _ex_public(e: Exercise, show_answer: bool) -> dict:
    d = {"id": e.id, "title": e.title, "level": e.level, "instructions": e.instructions, "material": {"text": (e.material or {}).get("text", ""),
         "url": (e.material or {}).get("url", "")}}
    if show_answer:
        d["answer"] = e.answer
    return d


def _ans_row(x: AssignmentAnswer, a: Assignment, reveal: bool) -> dict:
    out = {"id": x.id, "exercise_id": x.exercise_id, "response": x.response, "late": x.late, "submitted_at": _iso(x.submitted_at),
           "graded": x.graded_at is not None, "graded_at": _iso(x.graded_at), "needs_regrade": bool(x.needs_regrade)}
    if reveal:
        out.update({"scores": x.scores, "total": core.answer_total(x, a.rubric), "comment": x.comment})
    return out


@router.get("/classroom/assignments/{aid}")
def assignment(aid: int, user: User = Depends(participant), db: Session = Depends(get_db)):
    a, c = _assignment(db, aid)
    teacher = _access(db, user, c)
    if not teacher and not a.published:
        raise HTTPException(404, "الواجب غير موجود")
    exs = {e.id: e for e in db.scalars(select(Exercise).where(Exercise.id.in_(a.exercise_ids or [0])))}
    out = {**_a_row(a, db if teacher else None), "class_name": c.name, "is_teacher": teacher, "labels": VERDICT_LABELS, "grades": EVIDENCE_GRADES}
    if teacher:
        out["exercises"] = [_ex_public(exs[i], True) for i in a.exercise_ids if i in exs]
        return out
    mine = {x.exercise_id: x for x in db.scalars(select(AssignmentAnswer).where(AssignmentAnswer.assignment_id == a.id,
                                                                                AssignmentAnswer.user_id == user.id))}
    items = []
    for i in a.exercise_ids or []:
        if i not in exs:
            continue
        x = mine.get(i)
        graded = x is not None and x.graded_at is not None
        # الحل النموذجي والدرجة بعد التصحيح (أو بعد الموعد للحل النموذجي)، فلا يعدّل الطالب إجابته بعد رؤيتها
        reveal_answer = graded or (core.is_late(a) and x is not None)
        items.append({**_ex_public(exs[i], reveal_answer), "mine": _ans_row(x, a, graded) if x else None})
    out["exercises"] = items
    out["result"] = core.student_result(a, list(mine.values())) if mine else core.student_result(a, [])
    return out


class AnswerIn(BaseModel):
    exercise_id: int
    label: str
    grade: str
    reasoning: str = Field("", max_length=5000)


@router.post("/classroom/assignments/{aid}/answers")
def answer(aid: int, body: AnswerIn, user: User = Depends(participant), db: Session = Depends(get_db)):
    a, c = _assignment(db, aid)
    if core.member(db, c, user) is None or not a.published:
        raise HTTPException(403, "هذا الواجب لطلاب الصف.")
    try:
        x = core.submit_answer(db, user, a, body.exercise_id, body.model_dump())
    except core.ClassError as e:
        _fail(e)
    db.commit()
    return _ans_row(x, a, False)


@router.get("/classroom/assignments/{aid}/answers")
def answers(aid: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    a, c = _assignment(db, aid)
    _teacher(user, c)
    names = {u.id: core.name_of(u) for _m, u in core.members(db, c)}
    rows = db.scalars(select(AssignmentAnswer).where(AssignmentAnswer.assignment_id == a.id).order_by(AssignmentAnswer.user_id, AssignmentAnswer.id))
    out = []
    for x in rows:
        auto = core.auto_scores(db.get(Exercise, x.exercise_id), a.rubric, x.response or {}) if db.get(Exercise, x.exercise_id) else {}
        out.append({**_ans_row(x, a, True), "user_id": x.user_id, "student": names.get(x.user_id) or core.name_of(db.get(User, x.user_id)),
                    "auto": auto})
    return {"rubric": a.rubric, "answers": out, "students": [{"user_id": k, "name": v} for k, v in names.items()]}


class GradeIn(BaseModel):
    scores: dict[str, float]
    comment: str = Field("", max_length=3000)


@router.post("/classroom/answers/{xid}/grade")
def grade(xid: int, body: GradeIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    x = db.get(AssignmentAnswer, xid)
    if x is None:
        raise HTTPException(404, "الإجابة غير موجودة")
    a, c = _assignment(db, x.assignment_id)
    _teacher(user, c)
    before = {"scores": x.scores, "comment": x.comment}
    try:
        done = core.grade_answer(db, user, a, x, body.scores, body.comment)
    except core.ClassError as e:
        _fail(e)
    record(db, user, "assignment.grade", "answer", x.id, before, {"scores": x.scores, "comment": x.comment})
    db.commit()
    return {**_ans_row(x, a, True), "assignment_done": done}


@router.get("/classroom/my-grades")
def my_grades(user: User = Depends(participant), db: Session = Depends(get_db)):
    """درجات الطالب نفسه فقط."""
    out = []
    for c in db.scalars(select(TrainingClass).join(ClassMember, ClassMember.class_id == TrainingClass.id).where(ClassMember.user_id == user.id)):
        rows = []
        for a in db.scalars(select(Assignment).where(Assignment.class_id == c.id, Assignment.published.is_(True)).order_by(Assignment.id)):
            mine = list(db.scalars(select(AssignmentAnswer).where(AssignmentAnswer.assignment_id == a.id, AssignmentAnswer.user_id == user.id)))
            titles = {e.id: e.title for e in db.scalars(select(Exercise).where(Exercise.id.in_(a.exercise_ids or [0])))}
            order = {eid: i for i, eid in enumerate(a.exercise_ids or [])}
            rows.append({"id": a.id, "title": a.title, "due_at": _iso(a.due_at), **core.student_result(a, mine),
                         "comments": [{"exercise": titles.get(x.exercise_id, "تمرين"), "n": order.get(x.exercise_id, 0) + 1, "text": x.comment}
                                      for x in sorted(mine, key=lambda y: order.get(y.exercise_id, 0)) if x.graded_at and x.comment]})
        out.append({"class_id": c.id, "class_name": c.name, "assignments": rows})
    return out


# ---------- جدول الدرجات ----------

@router.get("/classroom/classes/{cid}/gradebook")
def gradebook(cid: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    c = _class(db, cid)
    _teacher(user, c)
    return {"class_name": c.name, **core.gradebook(db, c)}


def _cell_text(x: dict) -> str | float:
    if x.get("unsubmitted") and x["status"] == "zero":
        return "0 (لم يُسلَّم)"
    if x["status"] == "regrade" and x["percent"] is not None:
        return f"{x['percent']:g} (يُعاد التصحيح)"
    if x["percent"] is not None:
        return x["percent"]
    return core.STATUS_AR[x["status"]] + (" (متأخر)" if x["late"] else "")


@router.get("/classroom/classes/{cid}/gradebook/export")
def gradebook_export(cid: int, fmt: str = "xlsx", auto: bool = False, user: User = Depends(current_user), db: Session = Depends(get_db)):
    c = _class(db, cid)
    _teacher(user, c)
    if fmt not in ("xlsx", "csv", "print"):
        raise HTTPException(422, "صيغة غير معروفة")
    gb = core.gradebook(db, c)
    cols = [("name", "الطالب"), ("email", "البريد")]
    cols += [(f"a{a['id']}", f"{a['title']} (من 100)") for a in gb["assignments"]]
    cols += [("late", "تسليمات متأخرة"), ("average", "المعدل (من 100)")]
    rows = []
    for r in gb["rows"]:
        row = {"name": r["name"], "email": r["email"], "average": r["average"] if r["average"] is not None else "—",
               "late": sum(1 for x in r["cells"].values() if x["late"])}
        for a in gb["assignments"]:
            row[f"a{a['id']}"] = _cell_text(r["cells"][a["id"]])
        rows.append(row)
    t = ex.Table(title=f"درجات صف {c.name}", columns=cols, rows=rows,
                 meta={"count_label": "عدد الطلاب",
                       "note": "الدرجة نسبة مئوية لكل واجب مصحّح بالكامل. «بانتظار التصحيح»: سلّم الطالب ولم يُصحَّح تعليله بعد. "
                               "الواجب الذي انتهى موعده دون تسليم يُحسب في المعدل صفرًا."})
    return ex.respond(t, fmt, ex.context(db), key="training", label="درجات صف", title=c.name, autoprint=auto)


# ---------- التحدي الأسبوعي ----------

def _challenge_out(db: Session, user: User, c: TrainingClass, ch: WeeklyChallenge | None, teacher: bool) -> dict:
    if ch is None:
        return {"challenge": None, "is_teacher": teacher}
    e = db.get(Exercise, ch.exercise_id)
    mine = db.scalar(select(ChallengeEntry).where(ChallengeEntry.challenge_id == ch.id, ChallengeEntry.user_id == user.id))
    return {"is_teacher": teacher, "week": ch.week, "chosen": ch.chosen_by is not None, "open_scope": e.scope == "open",
            "challenge": {**_ex_public(e, teacher or mine is not None), "challenge_id": ch.id},
            "labels": VERDICT_LABELS, "grades": EVIDENCE_GRADES,
            "mine": {"score": mine.score, "response": mine.response, "feedback": training.grade(e, mine.response)[1]} if mine else None,
            "leaderboard": core.leaderboard(db, ch, user)}


@router.get("/classroom/classes/{cid}/challenge")
def challenge(cid: int, user: User = Depends(participant), db: Session = Depends(get_db)):
    c = _class(db, cid)
    teacher = _access(db, user, c)
    ch = core.challenge_for(db, c)
    db.commit()
    return _challenge_out(db, user, c, ch, teacher)


class ChallengeSet(BaseModel):
    exercise_id: int


@router.post("/classroom/classes/{cid}/challenge")
def set_challenge(cid: int, body: ChallengeSet, user: User = Depends(current_user), db: Session = Depends(get_db)):
    c = _class(db, cid)
    _teacher(user, c)
    try:
        ch = core.set_challenge(db, user, c, body.exercise_id)
    except core.ClassError as e:
        _fail(e)
    db.commit()
    return _challenge_out(db, user, c, ch, True)


class ChallengeAnswer(BaseModel):
    label: str
    grade: str
    reasoning: str = Field("", max_length=5000)


@router.post("/classroom/challenges/{chid}/answer")
def challenge_answer(chid: int, body: ChallengeAnswer, user: User = Depends(participant), db: Session = Depends(get_db)):
    ch = db.get(WeeklyChallenge, chid)
    if ch is None:
        raise HTTPException(404, "التحدي غير موجود")
    c = _class(db, ch.class_id)
    if core.member(db, c, user) is None:
        raise HTTPException(403, "التحدي لطلاب الصف.")
    if ch.week != core.current_week(db):
        raise HTTPException(422, "انتهى أسبوع هذا التحدي.")
    try:
        core.enter_challenge(db, user, ch, body.model_dump())
    except core.ClassError as e:
        _fail(e)
    db.commit()
    return _challenge_out(db, user, c, ch, False)


# ---------- البيئة التجريبية: التمارين ومراجعة المنسوخ ----------

def _ex_full(e: Exercise) -> dict:
    meta = e.meta or {}
    return {"id": e.id, "title": e.title, "level": e.level, "instructions": e.instructions, "material": e.material, "answer": e.answer,
            "published": e.published, "scope": e.scope, "from_case": meta.get("origin") == "claim", "reviewed": bool(meta.get("reviewed")),
            "anonymized": summary_ar(meta.get("replaced") or {}) if meta.get("origin") == "claim" else "",
            "created_at": _iso(e.created_at)}


@router.get("/classroom/exercises")
def exercises(user: User = Depends(require("training.manage")), db: Session = Depends(get_db)):
    if training.seed(db):
        db.commit()
    return [_ex_full(e) for e in db.scalars(select(Exercise).order_by(Exercise.id.desc()))]


@router.get("/classroom/exercises/{eid}")
def exercise(eid: int, user: User = Depends(require("training.manage")), db: Session = Depends(get_db)):
    e = db.get(Exercise, eid)
    if e is None:
        raise HTTPException(404, "التمرين غير موجود")
    return {**_ex_full(e), "labels": VERDICT_LABELS, "grades": EVIDENCE_GRADES}


class ExerciseEdit(BaseModel):
    title: str = Field(max_length=300)
    level: str = "متوسط"
    instructions: str = Field("", max_length=5000)
    text: str = Field(max_length=20000)
    answer: dict
    scope: str = "class"
    published: bool = False
    anonymization_checked: bool = False  # «راجعتُ التجهيل»: مطلوب لنشر حالة منسوخة أول مرة


@router.put("/classroom/exercises/{eid}")
def edit_exercise(eid: int, body: ExerciseEdit, user: User = Depends(require("training.manage")), db: Session = Depends(get_db)):
    """مراجعة المدرّس قبل النشر: يعدّل النص المُجهّل والحل، ويختار هل يظهر في التمارين العامة أم للصفوف فقط."""
    e = db.get(Exercise, eid)
    if e is None:
        raise HTTPException(404, "التمرين غير موجود")
    if not body.title.strip() or not body.text.strip():
        raise HTTPException(422, "اكتب العنوان ونص المادة")
    if body.scope not in ("open", "class") or body.level not in ("مبتدئ", "متوسط", "متقدم"):
        raise HTTPException(422, "اختر النطاق والمستوى من القائمة")
    try:
        ans = training.validate_answer(body.answer)
    except ValueError as x:
        raise HTTPException(422, str(x)) from None
    was = e.published
    meta0 = e.meta or {}
    if body.published and meta0.get("origin") == "claim" and not meta0.get("reviewed") and not body.anonymization_checked:
        raise HTTPException(422, "أكّد أنك راجعت التجهيل: اقرأ النص كاملًا وقارنه بالأصل، ثم ضع علامة «راجعتُ التجهيل».")
    e.title, e.level, e.instructions = body.title.strip(), body.level, body.instructions.strip()
    e.material = {**(e.material or {}), "text": body.text.strip()}
    e.answer, e.scope, e.published = ans, body.scope, body.published
    meta = dict(e.meta or {})
    if body.published:
        meta.update({"reviewed": True, "reviewed_by": user.id})
    e.meta = meta
    if body.published and not was:
        record(db, user, "training.review", "exercise", e.id, None, {"scope": e.scope})
    db.commit()
    return _ex_full(e)


@router.get("/classroom/exercises/{eid}/original")
def exercise_original(eid: int, user: User = Depends(require("training.manage")), db: Session = Depends(get_db)):
    """النص الأصلي قبل التجهيل، ليقارنه المدرّس بالمُجهّل. متاح للمسودة وحدها (قبل النشر)؛ ولا يُحفظ مع التمرين."""
    from marsad.claims.core import current_verdict
    from marsad.models import Claim

    e = db.get(Exercise, eid)
    meta = (e.meta or {}) if e else {}
    if e is None or meta.get("origin") != "claim":
        raise HTTPException(404, "لا أصل لهذا التمرين")
    if meta.get("reviewed"):
        raise HTTPException(410, "نُشر التمرين بعد المراجعة، فلم يعد الأصل يُعرض هنا.")
    claim = db.get(Claim, meta.get("claim_id"))
    if claim is None:
        raise HTTPException(404, "حُذفت الحالة الأصلية")
    v = current_verdict(claim, approved_only=True)
    ev = [x for x in claim.evidence if x.kind != "note" or x.note]
    lines = [" — ".join(p for p in (x.title, x.note) if p) for x in ev]
    text = claim.text + ("\n\nما وجده الفريق أثناء التحقق:\n" + "\n".join(f"• {t}" for t in lines if t) if lines else "")
    return {"text": text, "explanation": v.explanation if v else "", "speaker": claim.speaker or ""}


class CheckTexts(BaseModel):
    texts: list[str] = Field(default_factory=list, max_length=10)


@router.post("/classroom/anonymize/check")
def anonymize_check(body: CheckTexts, user: User = Depends(require("training.manage"))):
    """ما يُشتبه أنه بقي من أسماء أو أرقام في نصوص التمرين (لإبرازه في شاشة المراجعة)."""
    return {"suspects": [leftovers(t[:30000]) for t in body.texts]}


@router.get("/claims/{cid}/to-training")
def copy_state(cid: int, user: User = Depends(require("training.copy")), db: Session = Depends(get_db)):
    """هل نُسخت هذه الحالة إلى التدريب؟ فيظهر الزر «نُسخ إلى التدريب» معطّلًا مع رابط المسودة."""
    for e in db.scalars(select(Exercise).where(Exercise.meta.is_not(None))):
        if (e.meta or {}).get("claim_id") == cid and (e.meta or {}).get("origin") == "claim":
            return {"copied": True, "id": e.id, "published": e.published,
                    "can_review": "training.manage" in effective_permissions(user)}
    return {"copied": False}


@router.post("/claims/{cid}/to-training")
def copy_to_training(cid: int, user: User = Depends(require("training.copy")), db: Session = Depends(get_db)):
    from marsad.models import Claim

    c = db.get(Claim, cid)
    if c is None:
        raise HTTPException(404, "الادّعاء غير موجود")
    try:
        e = core.copy_claim(db, user, c)
    except core.ClassError as x:
        _fail(x)
    record(db, user, "training.copy", "claim", cid, None, {"exercise_id": e.id})
    # تنبيه شخصي للمدرّسين بأن مسودة تنتظر المراجعة (لا تنبيه عام يراه الصحفيون)
    from marsad.models.engines import Notification

    for u in db.scalars(select(User).where(User.is_active.is_(True))):
        if u.id != user.id and "classes.teach" in effective_permissions(u):
            db.add(Notification(user_id=u.id, kind="class.draft",
                                text=f"حالة جديدة نُسخت إلى التدريب وتنتظر مراجعتك قبل النشر: {e.title}\n/training/sandbox/{e.id}"))
    db.commit()
    return {"id": e.id, "title": e.title, "anonymized": summary_ar((e.meta or {}).get("replaced") or {}),
            "can_review": "training.manage" in effective_permissions(user)}


# ---------- الدروس التفاعلية ----------

@router.get("/classroom/lessons")
def lesson_list(user: User = Depends(participant), db: Session = Depends(get_db)):
    prog = lessons.progress(db, user)
    return [{"key": d["key"], "title": d["title"], "summary": d.get("summary", ""), "minutes": d.get("minutes"),
             **lessons.summary(prog.get(d["key"]), d)} for d in lessons.all_lessons()]


@router.get("/classroom/lessons/{key}")
def lesson(key: str, user: User = Depends(participant), db: Session = Depends(get_db)):
    d = lessons.get(key)
    if d is None:
        raise HTTPException(404, "الدرس غير موجود")
    p = lessons.progress(db, user).get(key)
    keys = [x["key"] for x in lessons.all_lessons()]
    i = keys.index(key)
    # ما حُلّ من قبل يُعرض بجوابه وتعليله
    solved = {}
    for qi, a in ((p.answers if p else None) or {}).items():
        if a.get("solved") or a.get("revealed"):
            q = d["practice"][int(qi)]
            solved[qi] = {"answer": q["answer"], "why": q["why"], "revealed": not a.get("solved")}
    return {**lessons.public(d), **lessons.summary(p, d), "solved_items": solved,
            "next": keys[i + 1] if i + 1 < len(keys) else None, "prev": keys[i - 1] if i else None}


class CheckIn(BaseModel):
    question: int
    choice: int


@router.post("/classroom/lessons/{key}/check")
def lesson_check(key: str, body: CheckIn, user: User = Depends(participant), db: Session = Depends(get_db)):
    try:
        out = lessons.check(db, user, key, body.question, body.choice)
    except lessons.LessonError as e:
        raise HTTPException(404 if "غير موجود" in str(e) else 422, str(e)) from None
    db.commit()
    return out


CERT_CSS = """@page{size:A4 landscape;margin:0}*{box-sizing:border-box}body{margin:0;font-family:'Marsad','Noto Naskh Arabic','Tahoma',sans-serif;color:#1d2433;background:#f3f1ec}
.bar{padding:12px 20px;display:flex;flex-wrap:wrap;gap:12px;align-items:center;background:#fff;border-bottom:1px solid #ddd}.bar button,.bar a.b{font:inherit;padding:8px 18px;border-radius:8px;border:0;background:#0f5c4d;color:#fff;cursor:pointer;text-decoration:none}
.wrap{padding:16px 0;overflow:hidden}.cert{width:277mm;min-height:190mm;margin:0 auto;background:#fff;border:3px double #0f5c4d;padding:16mm 22mm;text-align:center;display:flex;flex-direction:column;gap:5mm}
.brand{font-size:15pt;color:#0f5c4d;letter-spacing:.5px}h1{font-size:30pt;margin:0}.name{font-size:26pt;font-weight:700;border-bottom:1px solid #c9c2b0;display:inline-block;padding:0 12mm 2mm}
p{font-size:14pt;line-height:1.9;margin:0}table{margin:0 auto;border-collapse:collapse;font-size:12.5pt}td{padding:1.2mm 6mm;border-bottom:1px solid #eee;text-align:right}td.s{color:#0f5c4d;white-space:nowrap}
.foot{margin-top:auto;display:flex;justify-content:space-between;font-size:12pt;color:#555}.need{max-width:560px;margin:40px auto;background:#fff;border:1px solid #ddd;border-radius:12px;padding:24px;font-size:17px;line-height:1.9}
@media screen and (max-width:1100px){.cert{zoom:var(--k,1)}}
@media print{.bar{display:none}body{background:#fff}.wrap{padding:0}.cert{margin:0 auto;border-color:#0f5c4d;zoom:1!important}}"""
# على الشاشة الصغيرة تُصغَّر الشهادة لتُرى كاملة (الطباعة تبقى A4 بالعرض)
CERT_FIT = ("<script>(function(){function fit(){var c=document.querySelector('.cert');if(!c)return;c.style.setProperty('--k',1);"
            "var k=Math.min(1,(document.documentElement.clientWidth-16)/c.offsetWidth);c.style.setProperty('--k',k)}"
            "window.addEventListener('resize',fit);window.addEventListener('load',fit);fit()})()</script>")


@router.get("/classroom/certificate", response_class=HTMLResponse)
def certificate(auto: bool = False, user: User = Depends(participant), db: Session = Depends(get_db)):
    """شهادة للطباعة أو الحفظ PDF: «شهادة إتمام» بعد الدروس كلها، و«شهادة مشاركة» قبل ذلك، مع درجة كل درس
    (ما أُصيب من أول محاولة). علامة «مرصد التحقق» وحدها: لا اسم جامعة ولا معهد ولا شعار."""
    from marsad.core.arabic import count_ar

    prog = lessons.progress(db, user)
    done = [(d, prog[d["key"]]) for d in lessons.all_lessons() if d["key"] in prog and prog[d["key"]].completed_at]
    if not done:
        raise HTTPException(422, "أتمم درسًا واحدًا على الأقل لتظهر شهادتك.")
    head = f"<style>{ex.font_faces()}{CERT_CSS}</style>"
    if not (user.full_name or "").strip():
        html = f"""<!doctype html><html lang="ar" dir="rtl"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>اكتب اسمك أولًا</title>{head}</head><body><div class="need" role="alert"><b>اكتب اسمك الكامل أولًا.</b><br>
تُكتب الشهادة باسمك كما تريد أن يظهر. اكتبه في صفحة «تفضيلاتي» ثم افتح الشهادة من جديد.<br><br>
<a class="b" href="/preferences#name">اكتب اسمي</a></div></body></html>"""
        return HTMLResponse(html, headers={"Content-Security-Policy": ex.PRINT_CSP})
    ctx = ex.context(db)
    last = max(p.completed_at for _d, p in done)
    total = len(lessons.all_lessons())
    full = len(done) == total
    rows = "".join(f"<tr><td>✓ {escape(d['title'])}</td><td class=\"s\">{lessons.summary(p, d)['first_try']} من {len(d['practice'])} من أول محاولة</td></tr>"
                   for d, p in done)
    script = ("<script>window.addEventListener('load',function(){(document.fonts?document.fonts.ready:Promise.resolve())"
              ".then(function(){setTimeout(function(){window.print()},150)})})</script>") if auto else ""
    kind = "شهادة إتمام" if full else "شهادة مشاركة"
    forms = ("درس", "درسين", "دروس", "درسًا", False)
    n = len(done)
    did = "درسًا واحدًا" if n == 1 else "درسين" if n == 2 else count_ar(n, forms)
    what = (f"أكمل جميع دروس التحقق التفاعلية ({count_ar(total, forms)})" if full
            else f"أكمل {did} من أصل {count_ar(total, forms)} في دروس التحقق التفاعلية")
    name = escape(user.full_name.strip())
    html = f"""<!doctype html><html lang="ar" dir="rtl"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{kind} — {name}</title>{head}</head><body>
<div class="bar"><button type="button" onclick="window.print()">اطبع أو احفظ PDF</button><span>اختر «حفظ بتنسيق PDF» في نافذة الطباعة لحفظ الشهادة ملفًا.</span></div>
<div class="wrap"><main class="cert" aria-label="{kind}"><div class="brand">مرصد التحقق</div><h1>{kind}</h1>
<p>تشهد هذه الوثيقة بأن</p><div><span class="name">{name}</span></div>
<p>{what}:</p><table>{rows}</table>
<div class="foot"><span>تاريخ آخر درس: {ex.fmt_date(last, ctx.tz)}</span><span>مرصد التحقق — التدريب على التحقق من المعلومات</span></div></main></div>{CERT_FIT}{script}</body></html>"""
    return HTMLResponse(html, headers={"Content-Security-Policy": ex.PRINT_CSP})


@router.get("/classroom/overview")
def overview(user: User = Depends(participant), db: Session = Depends(get_db)):
    """ملخص صفحة التدريب: الدروس المتممة، والواجبات المفتوحة، والمسودات المنتظرة للمدرّس."""
    prog = lessons.progress(db, user)
    total = len(lessons.all_lessons())
    done = sum(1 for p in prog.values() if p.completed_at)
    classes = list(db.scalars(select(TrainingClass).join(ClassMember, ClassMember.class_id == TrainingClass.id).where(ClassMember.user_id == user.id)))
    open_ = []
    now = utcnow()
    for c in classes:
        for a in db.scalars(select(Assignment).where(Assignment.class_id == c.id, Assignment.published.is_(True))):
            n = db.scalar(select(AssignmentAnswer.id).where(AssignmentAnswer.assignment_id == a.id, AssignmentAnswer.user_id == user.id).limit(1))
            if n is None and (a.due_at is None or a.due_at > now):
                open_.append({"id": a.id, "title": a.title, "class_name": c.name, "due_at": _iso(a.due_at)})
    drafts = 0
    if "training.manage" in effective_permissions(user):
        drafts = sum(1 for e in db.scalars(select(Exercise).where(Exercise.published.is_(False)))
                     if (e.meta or {}).get("origin") == "claim" and not (e.meta or {}).get("reviewed"))
    teaching = [] if not core.can_teach(user) else list(db.scalars(select(TrainingClass).where(
        TrainingClass.teacher_id == user.id, TrainingClass.archived.is_(False)).order_by(TrainingClass.id.desc())))
    to_grade = []
    for c in teaching:
        for a in db.scalars(select(Assignment).where(Assignment.class_id == c.id, Assignment.published.is_(True))):
            n = sum(1 for x in db.scalars(select(AssignmentAnswer).where(AssignmentAnswer.assignment_id == a.id))
                    if not core.is_graded(x, a.rubric))
            if n:
                to_grade.append({"id": a.id, "title": a.title, "class_name": c.name, "count": n})
    week = core.current_week(db)
    challenges = []
    for c in classes:
        if c.archived:
            continue
        ch = db.scalar(select(WeeklyChallenge).where(WeeklyChallenge.class_id == c.id, WeeklyChallenge.week == week))
        done_ch = bool(ch and db.scalar(select(ChallengeEntry.id).where(ChallengeEntry.challenge_id == ch.id, ChallengeEntry.user_id == user.id)))
        challenges.append({"class_id": c.id, "class_name": c.name, "done": done_ch})
    return {"lessons_done": done, "lessons_total": total, "open_assignments": open_, "drafts": drafts,
            "can_teach": core.can_teach(user) or core.is_admin(user),
            "classes": [{"id": c.id, "name": c.name, "students": len(core.members(db, c)), "teaching": True} for c in teaching]
                       + [{"id": c.id, "name": c.name, "teaching": False} for c in classes if not c.archived],
            "to_grade": to_grade, "challenges": challenges}
