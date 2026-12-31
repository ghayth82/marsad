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
public = APIRouter(tags=["public"])  # صفحات وروابط لا تحتاج دخولًا: التحقق من شهادة، ورابط دعوة الصف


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
           "students": n, "archived": c.archived, "is_teacher": teacher, "as_admin": as_admin, "created_at": _iso(c.created_at),
           "cert_show_teacher": bool(c.cert_show_teacher)}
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
    cert_show_teacher: bool | None = None  # يوافق المدرّس على ذكر اسمه واسم الصف في شهادات طلابه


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
    if body.cert_show_teacher is not None:
        c.cert_show_teacher = body.cert_show_teacher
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
    m = core.member(db, c, user)
    role = (m.role if m else None) or "student"
    return {**_class_row(db, c, False), "my_role": role, "my_role_ar": core.ROLES_AR.get(role, "متدرّب")}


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
                           "activated": bool(u.password_hash), "has_name": bool(u.full_name), "role": m.role or "student",
                           "role_ar": core.ROLES_AR.get(m.role or "student", "متدرّب")}
                          for m, u in core.members(db, c, None)]
    else:
        m = core.member(db, c, user)
        out["show_name"] = bool(m and m.show_name)
        out["my_role"] = (m.role if m else None) or "student"  # المراقب يعرف أنه مراقب: لا درجات ولا تحدٍّ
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


class RoleIn(BaseModel):
    role: str  # student | observer


@router.put("/classroom/classes/{cid}/members/{uid}")
def member_role(cid: int, uid: int, body: RoleIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """«متدرّب» يُصحَّح ويدخل الدرجات والتحدي؛ «مراقب» (زميل أو موظف) يتابع الصف ولا يدخل الدرجات."""
    c = _class(db, cid)
    _teacher(user, c)
    if body.role not in core.ROLES_AR:
        raise HTTPException(422, "اختر: متدرّب أو مراقب")
    m = db.scalar(select(ClassMember).where(ClassMember.class_id == c.id, ClassMember.user_id == uid))
    if m is None:
        raise HTTPException(404, "ليس عضوًا في الصف")
    before = m.role
    m.role = body.role
    record(db, user, "class.member_role", "class", c.id, {"user_id": uid, "role": before}, {"user_id": uid, "role": m.role})
    db.commit()
    return {"user_id": uid, "role": m.role, "role_ar": core.ROLES_AR[m.role]}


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


DOMAINS_KEY = "classroom.teacher_domains"
INVITE_SENT = ("سُجّلت الدعوة. أرسل الرابط إلى الطالب بنفسك. إن كان له حساب فسيجد الطلب في «صفوفي» ويقبله أو يرفضه؛ "
               "وإن لم يكن له حساب فيُنشأ له حساب متدرّب لبريد من النطاقات التي يسمح بها المدير، أو بعد موافقة المدير.")


def teacher_domains(db: Session) -> list[str]:
    return [d for d in (rbac.get_setting(db, DOMAINS_KEY, []) or []) if isinstance(d, str) and d]


def _invite_row(i, with_link: bool = True) -> dict:
    """للمدرّس: البريد وحالة واحدة «بانتظار القبول» لكل دعوة لم تُحسم، فلا يُعرف منها من له حساب ولا اسمه."""
    st = {"accepted": "قبل الدعوة", "declined": "اعتذر", "cancelled": "أُلغيت"}.get(i.status, "بانتظار القبول")
    out = {"id": i.id, "email": i.email, "status": "open" if i.status in ("pending", "admin") else i.status, "status_ar": st,
           "created_at": _iso(i.created_at)}
    if with_link and i.status in ("pending", "admin"):
        out["link"] = f"/join?invite={i.token}"
    return out


@router.post("/classroom/classes/{cid}/invite")
def invite(cid: int, body: InviteIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """دعوة طالب بالبريد. الرد واحد لكل بريد (لا يكشف من له حساب ولا اسمه)، ولا يُضاف أحد إلى الصف دون موافقته:
    صاحب الحساب يصله طلب انضمام يقبله أو يرفضه؛ والبريد الجديد يُنشأ له حساب متدرّب إن كان من نطاق يسمح به المدير،
    وإلا تنتظر الدعوة موافقة المدير. البرنامج لا يرسل بريدًا: الرابط يرسله المدرّس بنفسه."""
    import secrets as _s

    from marsad.models.classroom import ClassInvite
    from marsad.models.engines import Notification
    from marsad.text import clean_input

    c = _class(db, cid)
    _teacher(user, c)
    email = auth.normalize_email(body.email)
    if "@" not in email or "." not in email.split("@")[-1]:
        raise HTTPException(422, "البريد غير صحيح")
    old = db.scalar(select(ClassInvite).where(ClassInvite.class_id == c.id, ClassInvite.email == email,
                                             ClassInvite.status.in_(("pending", "admin"))))
    if old is not None:
        return {"status": "requested", "message": INVITE_SENT, "invite": _invite_row(old)}
    existing = db.scalar(select(User).where(User.email == email))
    inv = ClassInvite(class_id=c.id, email=email, full_name=clean_input(body.full_name)[:200], created_by=user.id,
                      token=_s.token_urlsafe(24))
    if existing is not None:
        inv.user_id, inv.status = existing.id, "pending"
        if core.member(db, c, existing) is None:
            db.add(Notification(user_id=existing.id, kind="class.invite",
                                text=f"دعوة من {core.name_of(user)} إلى صف «{c.name}». اقبلها أو اعتذر عنها من «صفوفي».\n/training/classes"))
        else:
            inv.status = "accepted"  # عضو من قبل: لا شيء يتغيّر، والرد هو نفسه
    elif email.split("@")[-1] in teacher_domains(db):
        inv.user_id, inv.status = _new_trainee(db, user, email, inv.full_name).id, "pending"
    else:
        inv.status = "admin"
        for u in db.scalars(select(User).where(User.is_active.is_(True))):
            if "users.manage" in effective_permissions(u):
                db.add(Notification(user_id=u.id, kind="class.invite",
                                    text=f"مدرّس صف «{c.name}» يطلب حساب متدرّب لبريد خارج النطاقات المسموح بها. وافق أو ارفض: /training/classes"))
    db.add(inv)
    db.flush()
    record(db, user, "class.invite", "class", c.id, None, {"invite_id": inv.id})
    db.commit()
    return {"status": "requested", "message": INVITE_SENT, "invite": _invite_row(inv)}


def _new_trainee(db: Session, actor: User, email: str, full_name: str) -> User:
    role = db.scalar(select(Role).where(Role.key == "trainee"))
    if role is None:
        raise HTTPException(422, "دور «المتدرّب» غير موجود. اطلب من المدير إعادته.")
    student = User(email=email, full_name=full_name)
    db.add(student)
    db.flush()
    rbac.assign_role(db, actor, student, role)  # دور المتدرّب وحده: المدرّس لا يمنح غيره
    return student


@router.get("/classroom/classes/{cid}/invites")
def class_invites(cid: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    from marsad.models.classroom import ClassInvite

    c = _class(db, cid)
    _teacher(user, c)
    rows = db.scalars(select(ClassInvite).where(ClassInvite.class_id == c.id).order_by(ClassInvite.id.desc()).limit(300))
    return {"invites": [_invite_row(i) for i in rows]}


@router.delete("/classroom/invites/{iid}")
def cancel_invite(iid: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    from marsad.models.classroom import ClassInvite

    i = db.get(ClassInvite, iid)
    if i is None:
        raise HTTPException(404, "الدعوة غير موجودة")
    _teacher(user, _class(db, i.class_id))
    if i.status in ("pending", "admin"):
        i.status, i.decided_at = "cancelled", utcnow()
    db.commit()
    return _invite_row(i)


def _mine(db: Session, user: User, i) -> bool:
    return i.user_id == user.id or (i.user_id is None and i.email == user.email)


@router.get("/classroom/invites")
def my_invites(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """طلبات الانضمام إلى صفوف لم أقبلها بعد (ولطلبات الحسابات الجديدة: ما ينتظر موافقة المدير إن كنت مديرًا)."""
    from marsad.models.classroom import ClassInvite

    rows = db.scalars(select(ClassInvite).where(ClassInvite.status == "pending",
                                                (ClassInvite.user_id == user.id) | (ClassInvite.email == user.email)))
    out = []
    for i in rows:
        c = db.get(TrainingClass, i.class_id)
        if c is not None and not c.archived and core.member(db, c, user) is None:
            t = db.get(User, c.teacher_id) if c.teacher_id else None
            out.append({"id": i.id, "class_name": c.name, "teacher": core.name_of(t), "created_at": _iso(i.created_at)})
    admin = []
    if core.is_admin(user):
        for i in db.scalars(select(ClassInvite).where(ClassInvite.status == "admin").order_by(ClassInvite.id)):
            c = db.get(TrainingClass, i.class_id)
            admin.append({"id": i.id, "email": i.email, "class_name": c.name if c else "", "created_at": _iso(i.created_at),
                          "teacher": core.name_of(db.get(User, i.created_by)) if i.created_by else "—"})
    return {"invites": out, "admin": admin, "domains": teacher_domains(db) if core.is_admin(user) else None}


class DecideIn(BaseModel):
    accept: bool


@router.post("/classroom/invites/{iid}/answer")
def answer_invite(iid: int, body: DecideIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """صاحب الدعوة يقبل (فيصير عضوًا في الصف) أو يعتذر."""
    from marsad.models.classroom import ClassInvite

    i = db.get(ClassInvite, iid)
    if i is None or not _mine(db, user, i) or i.status != "pending":
        raise HTTPException(404, "الدعوة غير موجودة")
    c = _class(db, i.class_id)
    if body.accept:
        if not core.is_student(user):
            raise HTTPException(403, "حسابك لا يملك التدريب. اطلبه من المدير ثم اقبل الدعوة.")
        core.add_member(db, c, user)
    i.status, i.decided_at, i.user_id = ("accepted" if body.accept else "declined"), utcnow(), user.id
    record(db, user, "class.invite_answer", "class", c.id, None, {"invite_id": i.id, "accepted": body.accept})
    db.commit()
    return {"status": i.status, "class_id": c.id}


@router.post("/classroom/admin/invites/{iid}")
def admin_invite(iid: int, body: DecideIn, user: User = Depends(require("users.manage")), db: Session = Depends(get_db)):
    """المدير يوافق على حساب متدرّب لبريد خارج النطاقات المسموح بها (فيصير طلب انضمام عاديًا) أو يرفضه."""
    from marsad.models.classroom import ClassInvite

    i = db.get(ClassInvite, iid)
    if i is None or i.status != "admin":
        raise HTTPException(404, "الطلب غير موجود")
    if body.accept:
        existing = db.scalar(select(User).where(User.email == i.email))
        i.user_id = existing.id if existing is not None else _new_trainee(db, user, i.email, i.full_name).id
        i.status = "pending"
    else:
        i.status, i.decided_at = "declined", utcnow()
    record(db, user, "class.invite_admin", "class", i.class_id, None, {"invite_id": i.id, "accepted": body.accept})
    db.commit()
    return {"status": i.status}


class DomainsIn(BaseModel):
    domains: list[str] = Field(default_factory=list, max_length=50)


@router.put("/classroom/settings/domains")
def put_domains(body: DomainsIn, user: User = Depends(require("users.manage")), db: Session = Depends(get_db)):
    """«نطاقات بريد مسموح للمدرّسين»: ينشئ المدرّس حساب متدرّب مباشرة لبريد من هذه النطاقات فقط."""
    out = []
    for d in body.domains:
        d = d.strip().lower().lstrip("@")
        if d and "." in d and " " not in d and d not in out:
            out.append(d[:100])
    rbac.set_setting(db, DOMAINS_KEY, out, user)
    db.commit()
    return {"domains": out}


@public.get("/api/classroom/join/{token}", include_in_schema=False)
def join_link(token: str, db: Session = Depends(get_db)):
    """رابط الدعوة الذي أرسله المدرّس: لحساب لم يُفعَّل بعد يُعطى رابط تفعيل جديد، ولغيره «ادخل واقبل الدعوة»."""
    from marsad.models.classroom import ClassInvite

    i = db.scalar(select(ClassInvite).where(ClassInvite.token == token[:64])) if token else None
    if i is None or i.status not in ("pending", "admin"):
        raise HTTPException(404, "الدعوة غير موجودة أو انتهت. اطلب رابطًا جديدًا من مدرّسك.")
    c = db.get(TrainingClass, i.class_id)
    if i.status == "admin":
        return {"class_name": c.name if c else "", "waiting": True}
    u = db.get(User, i.user_id) if i.user_id else None
    if u is not None and not u.password_hash and u.is_active:
        tok = auth.create_invite(db, u, u)
        db.commit()
        return {"class_name": c.name if c else "", "activate": tok}
    return {"class_name": c.name if c else "", "login": True}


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
    peer_review: bool = False  # تقييم الزملاء للتعليل (مجهول بينهم)


def _assignment(db: Session, aid: int) -> tuple[Assignment, TrainingClass]:
    a = db.get(Assignment, aid)
    if a is None:
        raise HTTPException(404, "الواجب غير موجود")
    return a, db.get(TrainingClass, a.class_id)


def _a_row(a: Assignment, db: Session | None = None) -> dict:
    extra = {"graded_count": core.graded_count(db, a)} if db is not None else {}
    return {**extra, "id": a.id, "class_id": a.class_id, "title": a.title, "instructions": a.instructions, "exercise_ids": a.exercise_ids,
            "rubric": a.rubric, "due_at": _iso(a.due_at), "published": a.published, "overdue": core.is_late(a),
            "rubric_total": core.rubric_total(a.rubric or []), "peer_review": bool(a.peer_review), "released": a.released or {}}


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


class PublishIn(BaseModel):
    confirm_past: bool = False  # «انشر كما هو» بعد تنبيه أن موعد التسليم مضى


@router.post("/classroom/assignments/{aid}/publish")
def publish_assignment(aid: int, body: PublishIn | None = None, user: User = Depends(current_user), db: Session = Depends(get_db)):
    from fastapi.responses import JSONResponse

    a, c = _assignment(db, aid)
    _teacher(user, c)
    try:
        n = core.publish_assignment(db, c, a, bool(body and body.confirm_past))
    except core.PastDue as e:
        return JSONResponse({"detail": str(e), "past_due": True}, status_code=409)
    record(db, user, "assignment.publish", "assignment", a.id, None, {"notified": n})
    db.commit()
    return {**_a_row(a), "notified": n}


def _ex_public(e: Exercise, show_answer: bool, shown: int | None = None, hints: int = 0) -> dict:
    """التمرين للطالب: المادة كما انتشرت، والأدلة المكشوفة فقط (ما كشفه المدرّس أو الطالب تلميحًا)، وعدد الباقي.
    shown=None: كل الأدلة (المدرّس، أو بعد الحل)."""
    text, ev = training.split_material(e.material)
    k = len(ev) if shown is None or show_answer else min(len(ev), shown + hints)
    d = {"id": e.id, "title": e.title, "level": e.level, "instructions": e.instructions,
         "material": {"text": text, "url": (e.material or {}).get("url", ""), "evidence": ev[:k]},
         "evidence_total": len(ev), "evidence_hidden": len(ev) - k, "hints": hints, "hint_cost": training.HINT_COST,
         "investigate": [{"key": x, **core.INVESTIGATE_STEPS[x]} for x in core.investigate_steps(e)],
         "lab": {kk: vv for kk, vv in ((e.meta or {}).get("lab") or {}).items() if kk in ("image_url", "lat", "lon", "when")}}
    if show_answer:
        d["answer"] = e.answer
        d["lab"] = (e.meta or {}).get("lab") or {}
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
        out["exercises"] = [{**_ex_public(exs[i], True), "released": int((a.released or {}).get(str(i), 0))} for i in a.exercise_ids if i in exs]
        out["peer_review"] = bool(a.peer_review)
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
        reveal_answer = graded or (x is not None and (core.is_late(a) or bool((a.released or {}).get("solution"))))
        hints = training.hints_used(db, user.id, i, "assignment", a.id)
        items.append({**_ex_public(exs[i], reveal_answer, int((a.released or {}).get(str(i), 0)), hints),
                      "mine": {**_ans_row(x, a, graded), "peer": peer_for(db, x) if graded and a.peer_review else []} if x else None})
    out["exercises"] = items
    out["result"] = core.student_result(a, list(mine.values())) if mine else core.student_result(a, [])
    return out


class AnswerIn(BaseModel):
    exercise_id: int
    label: str
    grade: str
    reasoning: str = Field("", max_length=5000)
    steps: dict | None = None  # «حقق بنفسك»: ما وجده في كل خطوة


class HintIn(BaseModel):
    exercise_id: int


@router.post("/classroom/assignments/{aid}/hint")
def assignment_hint(aid: int, body: HintIn, user: User = Depends(participant), db: Session = Depends(get_db)):
    """يكشف الطالب الدليل التالي بنفسه قبل أن يجيب، ويُخصم من درجة التمرين 5٪ عن كل دليل."""
    a, c = _assignment(db, aid)
    if core.member(db, c, user) is None or not a.published or body.exercise_id not in (a.exercise_ids or []):
        raise HTTPException(403, "هذا الواجب لطلاب الصف.")
    if db.scalar(select(AssignmentAnswer.id).where(AssignmentAnswer.assignment_id == a.id, AssignmentAnswer.user_id == user.id,
                                                   AssignmentAnswer.exercise_id == body.exercise_id)):
        raise HTTPException(422, "سلّمت إجابتك عن هذا التمرين؛ الأدلة تظهر مع الحل النموذجي.")
    e = db.get(Exercise, body.exercise_id)
    n, _ev = training.open_hint(db, user.id, e, "assignment", a.id)
    db.commit()
    return _ex_public(e, False, int((a.released or {}).get(str(e.id), 0)), n)


class ReleaseIn(BaseModel):
    exercise_id: int
    count: int = Field(ge=0, le=50)


@router.post("/classroom/assignments/{aid}/release")
def release_evidence(aid: int, body: ReleaseIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """المدرّس يكشف للصف أول N من أدلة التمرين، خطوة بعد خطوة (دون أن يخسر الطلاب نقاطًا)."""
    a, c = _assignment(db, aid)
    _teacher(user, c)
    if body.exercise_id not in (a.exercise_ids or []):
        raise HTTPException(422, "هذا التمرين ليس في الواجب")
    a.released = {**(a.released or {}), str(body.exercise_id): body.count}
    if a.published and body.count:
        from marsad.models.engines import Notification

        for m, _u in core.members(db, c):
            db.add(Notification(user_id=m.user_id, kind="class.assignment",
                                text=f"كشف المدرّس دليلًا جديدًا في واجب «{a.title}».\n/training/assignments/{a.id}"))
    record(db, user, "assignment.release", "assignment", a.id, None, {"exercise_id": body.exercise_id, "count": body.count})
    db.commit()
    return {"released": a.released}


class SolutionIn(BaseModel):
    reveal: bool = True


@router.post("/classroom/assignments/{aid}/solution")
def reveal_solution(aid: int, body: SolutionIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """«اكشف الحل للجميع» في الحصة: يظهر الحل النموذجي لكل من سلّم إجابته، وتُقفل إجابته فلا تُعدَّل بعد رؤيته.
    من لم يسلّم بعد يراه حين يسلّم. لا يغيّر الدرجات."""
    a, c = _assignment(db, aid)
    _teacher(user, c)
    a.released = {**(a.released or {}), "solution": 1 if body.reveal else 0}
    if a.published and body.reveal:
        from marsad.models.engines import Notification

        for m, _u in core.members(db, c):
            db.add(Notification(user_id=m.user_id, kind="class.assignment",
                                text=f"كشف المدرّس الحل النموذجي لواجب «{a.title}» لمن سلّم.\n/training/assignments/{a.id}"))
    record(db, user, "assignment.solution", "assignment", a.id, None, {"reveal": body.reveal})
    db.commit()
    return {"released": a.released}


@router.get("/classroom/classes/{cid}/board")
def class_board(cid: int, aid: int | None = None, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """«لوحة الحصة» للمدرّس: من انضم، ومن سلّم الواجب الحالي، ونسبة كل حكم اختاره الطلاب (دون أسماء)."""
    c = _class(db, cid)
    _teacher(user, c)
    studs = core.members(db, c)
    joined = [{"name": core.name_of(u), "joined_at": _iso(m.joined_at), "activated": bool(u.password_hash)} for m, u in studs]
    stmt = select(Assignment).where(Assignment.class_id == c.id, Assignment.published.is_(True)).order_by(Assignment.id.desc())
    published = list(db.scalars(stmt))
    a = next((x for x in published if x.id == aid), None) if aid else (published[0] if published else None)
    out = {"class_id": c.id, "name": c.name, "joined": joined, "students": len(studs),
           "assignments": [{"id": x.id, "title": x.title} for x in published[:30]], "assignment": None}
    if a is None:
        return out
    ids = {u.id for _m, u in studs}
    rows = [x for x in db.scalars(select(AssignmentAnswer).where(AssignmentAnswer.assignment_id == a.id)) if x.user_id in ids]
    done_users = {x.user_id for x in rows}
    labels: dict[str, int] = {}
    for x in rows:
        lab = (x.response or {}).get("label") or ""
        if lab:
            labels[lab] = labels.get(lab, 0) + 1
    exs = {e.id: e for e in db.scalars(select(Exercise).where(Exercise.id.in_(a.exercise_ids or [0])))}
    correct = sorted({(exs[i].answer or {}).get("label", "") for i in a.exercise_ids or [] if i in exs} - {""})
    out["assignment"] = {"id": a.id, "title": a.title, "exercises": len(a.exercise_ids or []),
                         "submitted": sorted(core.name_of(u) for _m, u in studs if u.id in done_users),
                         "waiting": sorted(core.name_of(u) for _m, u in studs if u.id not in done_users),
                         "answers": len(rows), "labels": labels, "solution_shown": bool((a.released or {}).get("solution")),
                         "correct": correct}
    return out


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
    names = {u.id: core.name_of(u) for _m, u in core.members(db, c, None)}
    rows = db.scalars(select(AssignmentAnswer).where(AssignmentAnswer.assignment_id == a.id).order_by(AssignmentAnswer.user_id, AssignmentAnswer.id))
    out = []
    for x in rows:
        auto = core.auto_scores(db.get(Exercise, x.exercise_id), a.rubric, x.response or {}) if db.get(Exercise, x.exercise_id) else {}
        out.append({**_ans_row(x, a, True), "user_id": x.user_id, "student": names.get(x.user_id) or core.name_of(db.get(User, x.user_id)),
                    "auto": auto, "peer": peer_for(db, x, names) if a.peer_review else []})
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


def _status_text(x: dict) -> str:
    if x.get("unsubmitted") and x["status"] == "zero":
        return "لم يُسلَّم (صفر)"
    return core.STATUS_AR[x["status"]] + (" (متأخر)" if x["late"] else "")


@router.get("/classroom/classes/{cid}/gradebook/export")
def gradebook_export(cid: int, fmt: str = "xlsx", auto: bool = False, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """أعمدة الدرجات أرقام فقط (فارغة إن لم تتكوّن الدرجة)، والحالة في عمود منفصل، ومجموع كل معيار (الحكم، الدليل، التعليل…)،
    ورقم الطالب وبريده. المراقبون لا يظهرون."""
    c = _class(db, cid)
    _teacher(user, c)
    if fmt not in ("xlsx", "csv", "print"):
        raise HTTPException(422, "صيغة غير معروفة")
    gb = core.gradebook(db, c)
    assignments = {a.id: a for a in db.scalars(select(Assignment).where(Assignment.id.in_([x["id"] for x in gb["assignments"]] or [0])))}
    answers: dict[tuple[int, int], list[AssignmentAnswer]] = {}
    for x in db.scalars(select(AssignmentAnswer).where(AssignmentAnswer.assignment_id.in_(list(assignments) or [0]))):
        answers.setdefault((x.assignment_id, x.user_id), []).append(x)
    cols = [("user_id", "رقم الطالب"), ("name", "الطالب"), ("email", "البريد")]
    for ga in gb["assignments"]:
        a = assignments[ga["id"]]
        cols += [(f"a{a.id}", f"{a.title}: الدرجة من 100"), (f"s{a.id}", f"{a.title}: الحالة")]
        cols += [(f"a{a.id}_{r['key']}", f"{a.title}: {r['name']} (من {r['max'] * len(a.exercise_ids or []):g})") for r in a.rubric]
    cols += [("late", "تسليمات متأخرة"), ("average", "المعدل من 100"), ("average_note", "ملاحظة المعدل")]
    rows = []
    for r in gb["rows"]:
        row = {"user_id": r["user_id"], "name": r["name"], "email": r["email"], "average": r["average"], "average_note": r.get("average_note", ""),
               "late": sum(1 for x in r["cells"].values() if x["late"])}
        for ga in gb["assignments"]:
            a = assignments[ga["id"]]
            cell = r["cells"][a.id]
            row[f"a{a.id}"] = cell["percent"]
            row[f"s{a.id}"] = _status_text(cell)
            mine = answers.get((a.id, r["user_id"]), [])
            for k in a.rubric:
                got = [float((x.scores or {}).get(k["key"])) for x in mine if (x.scores or {}).get(k["key"]) is not None]
                row[f"a{a.id}_{k['key']}"] = round(sum(got), 2) if got else None
        rows.append(row)
    t = ex.Table(title=f"درجات صف {c.name}", columns=cols, rows=rows,
                 meta={"count_label": "عدد الطلاب",
                       "note": "الدرجة نسبة مئوية لكل واجب مصحّح بالكامل (فارغة إن لم تكتمل)، والحالة في العمود الذي بعدها. "
                               "الواجب الذي انتهى موعده دون تسليم يُحسب في المعدل صفرًا. المراقبون لا يظهرون في الجدول."})
    return ex.respond(t, fmt, ex.context(db), key="training", label="درجات صف", title=c.name, autoprint=auto)


# ---------- التحدي الأسبوعي ----------

def _challenge_out(db: Session, user: User, c: TrainingClass, ch: WeeklyChallenge | None, teacher: bool) -> dict:
    if ch is None:
        return {"challenge": None, "is_teacher": teacher}
    e = db.get(Exercise, ch.exercise_id)
    mine = db.scalar(select(ChallengeEntry).where(ChallengeEntry.challenge_id == ch.id, ChallengeEntry.user_id == user.id))
    return {"is_teacher": teacher, "week": ch.week, "chosen": ch.chosen_by is not None, "open_scope": e.scope == "open",
            "challenge": {**_ex_public(e, teacher or mine is not None, 0, training.hints_used(db, user.id, e.id, "challenge", ch.id)),
                          "challenge_id": ch.id},
            "labels": VERDICT_LABELS, "grades": EVIDENCE_GRADES,
            "mine": {"score": mine.score, "response": mine.response,
                     "feedback": training.grade(e, mine.response, int((mine.response or {}).get("hints") or 0))[1]} if mine else None,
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


@router.post("/classroom/challenges/{chid}/hint")
def challenge_hint(chid: int, user: User = Depends(participant), db: Session = Depends(get_db)):
    """دليل يكشفه الطالب في تحدي الأسبوع قبل أن يجيب (يخصم 5 من 100)."""
    ch = db.get(WeeklyChallenge, chid)
    if ch is None:
        raise HTTPException(404, "التحدي غير موجود")
    c = _class(db, ch.class_id)
    if core.member(db, c, user) is None or ch.week != core.current_week(db):
        raise HTTPException(403, "التحدي لطلاب الصف.")
    if db.scalar(select(ChallengeEntry.id).where(ChallengeEntry.challenge_id == ch.id, ChallengeEntry.user_id == user.id)):
        raise HTTPException(422, "سلّمت إجابتك؛ الأدلة ظاهرة مع الحل.")
    e = db.get(Exercise, ch.exercise_id)
    n, _ev = training.open_hint(db, user.id, e, "challenge", ch.id)
    db.commit()
    return _ex_public(e, False, 0, n)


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
    text, ev = training.split_material(e.material)
    return {"id": e.id, "title": e.title, "level": e.level, "instructions": e.instructions,
            "material": {**(e.material or {}), "text": text, "evidence": ev}, "answer": e.answer,
            "investigate": core.investigate_steps(e), "lab": meta.get("lab") or {}, "steps_all": core.INVESTIGATE_STEPS,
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
    evidence: list[str] | None = Field(None, max_length=20)  # الأدلة منفصلة عن المادة (تُكشف خطوة بعد خطوة)
    investigate: list[str] | None = None  # «حقق بنفسك»: مفاتيح الخطوات المطلوبة
    lab: dict | None = None  # نسخة تدريبية لأدوات «حقق بنفسك»: image_url، exif (نص)، lat، lon، when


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
    text, ev0 = training.split_material({**(e.material or {}), "text": body.text.strip()})
    ev = [x.strip()[:2000] for x in (body.evidence if body.evidence is not None else ev0) if x and x.strip()]
    e.material = {**(e.material or {}), "text": text, "evidence": ev}
    e.answer, e.scope, e.published = ans, body.scope, body.published
    meta = dict(e.meta or {})
    if body.investigate is not None:
        meta["investigate"] = [k for k in dict.fromkeys(body.investigate) if k in core.INVESTIGATE_STEPS]
    if body.lab is not None:
        from marsad.text import clean_input

        lab = {}
        u = clean_input(str(body.lab.get("image_url") or ""))[:1000]
        if u.startswith(("http://", "https://")):
            lab["image_url"] = u
        if body.lab.get("exif"):
            lab["exif"] = clean_input(str(body.lab["exif"]), multiline=True)[:3000]
        for k in ("lat", "lon"):
            try:
                if body.lab.get(k) not in (None, ""):
                    lab[k] = float(body.lab[k])
            except (TypeError, ValueError):
                raise HTTPException(422, "الإحداثيات أرقام") from None
        if body.lab.get("when"):
            lab["when"] = clean_input(str(body.lab["when"]))[:40]
        meta["lab"] = lab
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
        raise HTTPException(404, "الشائعة غير موجودة")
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

@router.get("/classroom/glossary")
def verdict_glossary(_: User = Depends(participant)):
    """سلم الأحكام كما يُدرَّس ويُصحَّح، بتعريف ومثال لكل حكم."""
    from marsad.classroom.glossary import glossary

    return glossary()


@router.get("/classroom/lessons")
def lesson_list(user: User = Depends(participant), db: Session = Depends(get_db)):
    prog = lessons.progress(db, user)
    return [{"key": d["key"], "title": d["title"], "summary": d.get("summary", ""), "minutes": d.get("minutes"),
             "custom": bool(d.get("custom")), **lessons.summary(prog.get(d["key"]), d)} for d in lessons.catalog(db, user)]


@router.get("/classroom/lessons/{key}")
def lesson(key: str, user: User = Depends(participant), db: Session = Depends(get_db)):
    cat = lessons.catalog(db, user)
    d = next((x for x in cat if x["key"] == key), None)
    if d is None:
        raise HTTPException(404, "الدرس غير موجود")
    p = lessons.progress(db, user).get(key)
    keys = [x["key"] for x in cat]
    i = keys.index(key)
    # ما حُلّ من قبل يُعرض بجوابه وتعليله (بصيغة السؤال التي رآها الطالب)
    qs = lessons.practice_for(d, user.id, p)
    solved = {}
    for qi, a in ((p.answers if p else None) or {}).items():
        if (a.get("solved") or a.get("revealed")) and int(qi) < len(qs):
            q = qs[int(qi)]
            solved[qi] = {"answer": q["answer"], "why": q["why"], "revealed": not a.get("solved")}
    return {**lessons.public(d, user.id, p), **lessons.summary(p, d), "solved_items": solved,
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


@router.post("/classroom/lessons/{key}/retake")
def lesson_retake(key: str, user: User = Depends(participant), db: Session = Depends(get_db)):
    """«أعد الدرس» بأسئلة بديلة، بعد 24 ساعة من جولة لم تبلغ فيها سؤالين من ثلاثة من أول محاولة."""
    try:
        lessons.retake(db, user, key)
    except lessons.LessonError as e:
        raise HTTPException(404 if "غير موجود" in str(e) else 422, str(e)) from None
    db.commit()
    return lesson(key, user, db)


CERT_CSS = """@page{size:A4 landscape;margin:0}*{box-sizing:border-box}body{margin:0;font-family:'Marsad','Noto Naskh Arabic','Tahoma',sans-serif;color:#1d2433;background:#f3f1ec}
.bar{padding:12px 20px;display:flex;flex-wrap:wrap;gap:12px;align-items:center;background:#fff;border-bottom:1px solid #ddd}.bar button,.bar a.b{font:inherit;padding:8px 18px;border-radius:8px;border:0;background:#0f5c4d;color:#fff;cursor:pointer;text-decoration:none}
.wrap{padding:16px 0;overflow:hidden}.cert{width:277mm;min-height:190mm;margin:0 auto;background:#fff;border:3px double #0f5c4d;padding:14mm 22mm;text-align:center;display:flex;flex-direction:column;gap:4mm}
.brand{font-size:15pt;color:#0f5c4d;letter-spacing:.5px}h1{font-size:30pt;margin:0}.name{font-size:26pt;font-weight:700;border-bottom:1px solid #c9c2b0;display:inline-block;padding:0 12mm 2mm}
p{font-size:14pt;line-height:1.9;margin:0}table{margin:0 auto;border-collapse:collapse;font-size:12.5pt}td{padding:1.2mm 6mm;border-bottom:1px solid #eee;text-align:right}td.s{color:#0f5c4d;white-space:nowrap}
.foot{margin-top:auto;display:flex;justify-content:space-between;gap:8mm;font-size:11.5pt;color:#555;text-align:right}.code{font-family:monospace;direction:ltr;unicode-bidi:embed}
.need{max-width:620px;margin:40px auto;background:#fff;border:1px solid #ddd;border-radius:12px;padding:24px;font-size:17px;line-height:1.9}.need li{margin:4px 0}
@media screen and (max-width:1100px){.cert{zoom:var(--k,1)}}
@media print{.bar{display:none}body{background:#fff}.wrap{padding:0}.cert{margin:0 auto;border-color:#0f5c4d;zoom:1!important}}"""
# على الشاشة الصغيرة تُصغَّر الشهادة لتُرى كاملة (الطباعة تبقى A4 بالعرض)
CERT_FIT = ("<script>(function(){function fit(){var c=document.querySelector('.cert');if(!c)return;c.style.setProperty('--k',1);"
            "var k=Math.min(1,(document.documentElement.clientWidth-16)/c.offsetWidth);c.style.setProperty('--k',k)}"
            "window.addEventListener('resize',fit);window.addEventListener('load',fit);fit()})()</script>")
LESSON_FORMS = ("درس", "درسين", "دروس", "درسًا", False)


def _page(title: str, body: str, csp: str) -> HTMLResponse:
    head = f"<style>{ex.font_faces()}{CERT_CSS}</style>"
    return HTMLResponse(f"""<!doctype html><html lang="ar" dir="rtl"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{title}</title>{head}</head><body>{body}</body></html>""", headers={"Content-Security-Policy": csp})


def _cert_class(db: Session, user: User) -> tuple[str, str]:
    """اسم الصف واسم المدرّس على الشهادة: من أول صف للطالب وافق مدرّسه على ذكر اسمه."""
    for c in db.scalars(select(TrainingClass).join(ClassMember, ClassMember.class_id == TrainingClass.id)
                        .where(ClassMember.user_id == user.id, ClassMember.role == "student").order_by(TrainingClass.id)):
        if c.cert_show_teacher and c.teacher_id:
            t = db.get(User, c.teacher_id)
            if t is not None and (t.full_name or "").strip():
                return c.name, t.full_name.strip()
    return "", ""


def _issue(db: Session, user: User, kind: str, rows: list[dict]) -> "Certificate":  # noqa: F821
    """شهادة برقم تسلسلي، تُعاد نفسها ما لم يتغيّر شيء (الاسم والنوع والدروس)."""
    import secrets as _s

    from marsad.models.classroom import Certificate

    cls, teacher = _cert_class(db, user)
    name = user.full_name.strip()
    last = db.scalar(select(Certificate).where(Certificate.user_id == user.id, Certificate.revoked.is_(False)).order_by(Certificate.id.desc()))
    if last and last.kind == kind and last.name == name and last.lessons == rows and last.class_name == cls and last.teacher_name == teacher:
        return last
    for _ in range(20):
        code = "MRS-" + "".join(_s.choice(core.CODE_ALPHABET) for _ in range(8))
        if db.scalar(select(Certificate.id).where(Certificate.code == code)) is None:
            break
    cert = Certificate(code=code, user_id=user.id, name=name, kind=kind, lessons=rows, class_name=cls, teacher_name=teacher)
    db.add(cert)
    db.flush()
    return cert


@router.get("/classroom/certificate", response_class=HTMLResponse)
def certificate(request: Request, auto: bool = False, user: User = Depends(participant), db: Session = Depends(get_db)):
    """شهادة للطباعة أو الحفظ PDF. «شهادة إتمام» لمن نجح في كل الدروس (سؤالان من ثلاثة على الأقل من أول محاولة في كل درس)،
    و«شهادة مشاركة» بما نجح فيه إن نجح في بعضها؛ ومن لم ينجح في أي درس تظهر له الدروس التي يعيدها وموعد الإعادة.
    لكل شهادة رقم تسلسلي ورابط تحقق عام (الاسم والتاريخ ونوع الشهادة فقط). علامة «مرصد التحقق» وحدها: لا جامعة ولا معهد."""
    prog = lessons.progress(db, user)
    all_ = lessons.catalog(db, user)
    passed = [(d, prog[d["key"]]) for d in all_ if d["key"] in prog and prog[d["key"]].passed_at]
    if not passed:
        todo = []
        for d in all_:
            p = prog.get(d["key"])
            st = lessons.summary(p, d)
            if p is None or not p.completed_at:
                todo.append(f"<li>{escape(d['title'])}: لم تكمله بعد.</li>")
            else:
                when = "الآن" if st["can_retake"] else _ui_dt(datetime.fromisoformat(st["retake_at"]), ex.context(db).tz)
                todo.append(f"<li>{escape(d['title'])}: {st['best_first']} من {st['total']} من أول محاولة. أعد الدرس بأسئلة جديدة ({when}).</li>")
        if not any(p.completed_at for p in prog.values()):
            raise HTTPException(422, "أتمم درسًا واحدًا على الأقل لتظهر شهادتك.")
        body = (f"<div class=\"need\" role=\"alert\"><div class=\"brand\">مرصد التحقق</div><b>لم تبلغ درجة النجاح في أي درس بعد.</b><br>"
                f"النجاح في الدرس: {lessons.PASS_MARK} من 3 أسئلة على الأقل من أول محاولة. من لم ينجح يعيد الدرس بعد 24 ساعة بأسئلة بديلة."
                f"<ul>{''.join(todo)}</ul><a class=\"b\" href=\"/training/lessons\">إلى الدروس</a></div>")
        return _page("الشهادة لم تكتمل", body, ex.PRINT_CSP)
    if not (user.full_name or "").strip():
        body = """<div class="need" role="alert"><b>اكتب اسمك الكامل أولًا.</b><br>
تُكتب الشهادة باسمك كما تريد أن يظهر. اكتبه في صفحة «تفضيلاتي» ثم افتح الشهادة من جديد.<br><br>
<a class="b" href="/preferences#name">اكتب اسمي</a></div>"""
        return _page("اكتب اسمك أولًا", body, ex.PRINT_CSP)
    ctx = ex.context(db)
    total = len(all_)
    full = len(passed) == total
    kind = "completion" if full else "participation"
    rows = [{"key": d["key"], "title": d["title"], "first_try": p.best_first or 0, "total": len(d["practice"])} for d, p in passed]
    cert = _issue(db, user, kind, rows)
    db.commit()
    last = max(p.passed_at for _d, p in passed)
    table = "".join(f"<tr><td>✓ {escape(r['title'])}</td><td class=\"s\">{r['first_try']} من {r['total']} من أول محاولة</td></tr>" for r in rows)
    script = ("<script>window.addEventListener('load',function(){(document.fonts?document.fonts.ready:Promise.resolve())"
              ".then(function(){setTimeout(function(){window.print()},150)})})</script>") if auto else ""
    title = "شهادة إتمام" if full else "شهادة مشاركة"
    n = len(passed)
    did = "درس واحد" if n == 1 else "درسين" if n == 2 else ex_count(n)
    # صياغة محايدة: «بإتمام …» لا «أكمل/أكملت»
    what = (f"بإتمام جميع دروس التحقق التفاعلية ({ex_count(total)}) بنجاح" if full
            else f"بإتمام {did} بنجاح من أصل {ex_count(total)} في دروس التحقق التفاعلية")
    name = escape(cert.name)
    cls = (f"<p>في صف «{escape(cert.class_name)}» مع المدرّس {escape(cert.teacher_name)}</p>" if cert.class_name else "")
    verify = str(request.base_url).rstrip("/") + f"/certificate/verify/{cert.code}"
    body = f"""<div class="bar"><button type="button" onclick="window.print()">اطبع أو احفظ PDF</button><span>اختر «حفظ بتنسيق PDF» في نافذة الطباعة لحفظ الشهادة ملفًا.</span></div>
<div class="wrap"><main class="cert" aria-label="{title}"><div class="brand">مرصد التحقق</div><h1>{title}</h1>
<p>تشهد هذه الوثيقة لـ</p><div><span class="name">{name}</span></div>
<p>{what}:</p><table>{table}</table>{cls}
<div class="foot"><span>تاريخ النجاح في آخر درس: {ex.fmt_date(last, ctx.tz)}<br>الرقم التسلسلي: <span class="code">{cert.code}</span></span>
<span>للتحقق من الشهادة: <span class="code">{escape(verify)}</span><br>مرصد التحقق — التدريب على التحقق من المعلومات</span></div></main></div>{CERT_FIT}{script}"""
    return _page(f"{title} — {name}", body, ex.PRINT_CSP)


def _ui_dt(dt: datetime, tz) -> str:
    """الصيغة نفسها التي تعرضها الواجهة: «25/12/2026، 8:04 م» بتوقيت عمّان."""
    d = ex.local(dt, tz)
    h = d.hour % 12 or 12
    return f"{d.day}/{d.month}/{d.year}، {h}:{d.minute:02d} {'ص' if d.hour < 12 else 'م'}"


def ex_count(n: int) -> str:
    from marsad.core.arabic import count_ar

    return count_ar(n, LESSON_FORMS)


@public.get("/certificate/verify/{code}", include_in_schema=False)
def verify_certificate(code: str, db: Session = Depends(get_db)):
    """صفحة عامة: هل الشهادة صادرة فعلًا؟ الاسم ونوع الشهادة وتاريخها فقط، دون بريد ولا درجات ولا أي بيانات أخرى."""
    from marsad.models.classroom import Certificate

    code = "".join(ch for ch in (code or "").upper() if ch.isalnum() or ch == "-")[:20]
    c = db.scalar(select(Certificate).where(Certificate.code == code)) if code else None
    if c is None or c.revoked:
        body = '<div class="need" role="alert"><b>لا توجد شهادة بهذا الرقم.</b><br>تأكد من الرقم كما هو مكتوب على الشهادة.</div>'
        return _page("التحقق من شهادة", body, "default-src 'none'; style-src 'unsafe-inline'; font-src 'self'")
    kind = "شهادة إتمام" if c.kind == "completion" else "شهادة مشاركة"
    body = (f'<div class="need"><b>الشهادة صحيحة.</b><br>{kind} صادرة من «مرصد التحقق» باسم <b>{escape(c.name)}</b> '
            f"بتاريخ {ex.fmt_date(c.issued_at, ex.context(db).tz)}، برقم <span class=\"code\">{escape(c.code)}</span>.</div>")
    return _page("التحقق من شهادة", body, "default-src 'none'; style-src 'unsafe-inline'; font-src 'self'")


@router.get("/classroom/overview")
def overview(user: User = Depends(participant), db: Session = Depends(get_db)):
    """ملخص صفحة التدريب: الدروس المتممة، والواجبات المفتوحة، والمسودات المنتظرة للمدرّس."""
    prog = lessons.progress(db, user)
    total = len(lessons.catalog(db, user))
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


# ---------- «حقق بنفسك»: أدوات على نسخة تدريبية ----------

class SunTrainIn(BaseModel):
    lat: float
    lon: float
    when: str
    shadow_azimuth: float | None = None
    shadow_ratio: float | None = None


@router.post("/classroom/tools/sun")
def training_sun(body: SunTrainIn, _: User = Depends(participant)):
    """حاسبة الشمس والظل نفسها التي يستعملها الصحفيون، للتدريب: لا شائعة ولا دليل ولا ملف يُحفظ."""
    from marsad.api.labs import _parse_when
    from marsad.labs import sun

    if not (-90 <= body.lat <= 90 and -180 <= body.lon <= 180):
        raise HTTPException(422, "إحداثيات غير صحيحة")
    try:
        when = _parse_when(body.when)
    except HTTPException:
        raise
    except Exception:  # noqa: BLE001
        raise HTTPException(422, "الوقت بصيغة سنة-شهر-يوم ساعة:دقيقة") from None
    return sun.check_shadow(body.lat, body.lon, when, body.shadow_azimuth, body.shadow_ratio)


@router.post("/classroom/exercises/{eid}/lab/metadata")
def training_metadata(eid: int, _: User = Depends(participant), db: Session = Depends(get_db)):
    """«افحص البيانات» في تمرين «حقق بنفسك»: بيانات الصورة (EXIF) كما جهّزها المدرّس في النسخة التدريبية."""
    e = db.get(Exercise, eid)
    if e is None or not e.published or "metadata" not in core.investigate_steps(e):
        raise HTTPException(404, "التمرين غير موجود")
    return {"exif": ((e.meta or {}).get("lab") or {}).get("exif") or "لا بيانات وصفية في هذا الملف (حُذفت عند النشر على مواقع التواصل)."}


# ---------- تحليل الأسئلة للمدرّس ----------

@router.get("/classroom/classes/{cid}/analysis")
def item_analysis(cid: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """لكل سؤال في الدروس ولكل تمرين في واجبات الصف: نسبة الصواب من أول محاولة، وأكثر خيار خاطئ شيوعًا."""
    from collections import Counter

    c = _class(db, cid)
    _teacher(user, c)
    uids = [u.id for _m, u in core.members(db, c)]
    out_ex = []
    for a in db.scalars(select(Assignment).where(Assignment.class_id == c.id, Assignment.published.is_(True)).order_by(Assignment.id)):
        exs = {e.id: e for e in db.scalars(select(Exercise).where(Exercise.id.in_(a.exercise_ids or [0])))}
        rows = list(db.scalars(select(AssignmentAnswer).where(AssignmentAnswer.assignment_id == a.id,
                                                              AssignmentAnswer.user_id.in_(uids or [0]))))
        for eid in a.exercise_ids or []:
            e = exs.get(eid)
            if e is None:
                continue
            mine = [x for x in rows if x.exercise_id == eid]
            right = (e.answer or {}).get("label")
            ok = sum(1 for x in mine if (x.response or {}).get("label") == right)
            wrong = Counter((x.response or {}).get("label") for x in mine if (x.response or {}).get("label") != right)
            gok = sum(1 for x in mine if (x.response or {}).get("grade") == (e.answer or {}).get("grade"))
            top = wrong.most_common(1)
            out_ex.append({"assignment": a.title, "assignment_id": a.id, "exercise": e.title, "exercise_id": e.id, "answered": len(mine),
                           "verdict_pct": round(100 * ok / len(mine)) if mine else None,
                           "grade_pct": round(100 * gok / len(mine)) if mine else None,
                           "common_wrong": {"label": top[0][0], "n": top[0][1]} if top else None, "correct": right})
    return {"lessons": lessons.item_analysis(db, uids), "exercises": out_ex, "students": len(uids)}


# ---------- تقييم الزملاء ----------

PEER_PER_STUDENT = 2


def _peer_targets(db: Session, a: Assignment, user: User) -> list[AssignmentAnswer]:
    """إجابتان من إجابات الزملاء لكل طالب سلّم الواجب، تُختاران ثابتتين (لا يختار الطالب من يقيّم)."""
    import hashlib

    others = [x for x in db.scalars(select(AssignmentAnswer).where(AssignmentAnswer.assignment_id == a.id, AssignmentAnswer.user_id != user.id))
              if (x.response or {}).get("reasoning")]
    others.sort(key=lambda x: hashlib.sha256(f"{a.id}:{user.id}:{x.id}".encode()).hexdigest())
    return others[:PEER_PER_STUDENT]


@router.get("/classroom/assignments/{aid}/peer")
def peer_tasks(aid: int, user: User = Depends(participant), db: Session = Depends(get_db)):
    """ما يقيّمه الطالب من تعليلات زملائه (دون أسمائهم)، بمعايير الواجب اليدوية. بعد أن يسلّم إجابته هو."""
    from marsad.models.classroom import PeerReview

    a, c = _assignment(db, aid)
    if core.member(db, c, user) is None or not a.published or not a.peer_review:
        raise HTTPException(404, "لا تقييم زملاء في هذا الواجب")
    if not db.scalar(select(AssignmentAnswer.id).where(AssignmentAnswer.assignment_id == a.id, AssignmentAnswer.user_id == user.id).limit(1)):
        return {"tasks": [], "need_submit": True, "rubric": []}
    crit = [r for r in a.rubric if not r["auto"]]
    done = {p.answer_id: p for p in db.scalars(select(PeerReview).where(PeerReview.assignment_id == a.id, PeerReview.reviewer_id == user.id))}
    tasks = []
    for k, x in enumerate(_peer_targets(db, a, user), 1):
        e = db.get(Exercise, x.exercise_id)
        text, _ev = training.split_material(e.material if e else {})
        p = done.get(x.id)
        tasks.append({"answer_id": x.id, "label": f"زميل {k}", "exercise": e.title if e else "", "material": text,
                      "response": {kk: (x.response or {}).get(kk) for kk in ("label", "grade", "reasoning")},
                      "mine": {"scores": p.scores, "comment": p.comment} if p else None})
    return {"tasks": tasks, "rubric": crit, "need_submit": False}


class PeerIn(BaseModel):
    scores: dict[str, float]
    comment: str = Field("", max_length=2000)


@router.post("/classroom/peer/{xid}")
def peer_review(xid: int, body: PeerIn, user: User = Depends(participant), db: Session = Depends(get_db)):
    from marsad.models.classroom import PeerReview

    x = db.get(AssignmentAnswer, xid)
    if x is None:
        raise HTTPException(404, "الإجابة غير موجودة")
    a, c = _assignment(db, x.assignment_id)
    if core.member(db, c, user) is None or not a.peer_review or x.id not in {t.id for t in _peer_targets(db, a, user)}:
        raise HTTPException(403, "هذه الإجابة ليست من نصيبك في تقييم الزملاء.")
    crit = {r["key"]: r for r in a.rubric if not r["auto"]}
    scores = {}
    for k, v in body.scores.items():
        if k not in crit or not 0 <= float(v) <= crit[k]["max"]:
            raise HTTPException(422, "الدرجة خارج حدود المعيار")
        scores[k] = round(float(v), 2)
    p = db.scalar(select(PeerReview).where(PeerReview.answer_id == x.id, PeerReview.reviewer_id == user.id))
    if p is None:
        p = PeerReview(assignment_id=a.id, answer_id=x.id, reviewer_id=user.id)
        db.add(p)
    from marsad.text import clean_input

    p.scores, p.comment, p.submitted_at = scores, clean_input(body.comment, multiline=True)[:2000], utcnow()
    db.commit()
    return {"ok": True}


def peer_for(db: Session, x: AssignmentAnswer, names: dict | None = None) -> list[dict]:
    """تقييمات الزملاء لإجابة: للمدرّس بالأسماء (names)، ولصاحب الإجابة دونها."""
    from marsad.models.classroom import PeerReview

    out = []
    for k, p in enumerate(db.scalars(select(PeerReview).where(PeerReview.answer_id == x.id, PeerReview.submitted_at.is_not(None))), 1):
        out.append({"by": names.get(p.reviewer_id, "زميل") if names is not None else f"زميل {k}", "scores": p.scores, "comment": p.comment})
    return out


# ---------- ملف إنجاز الطالب ----------

@router.get("/classroom/portfolio", response_class=HTMLResponse)
def portfolio(auto: bool = False, user: User = Depends(participant), db: Session = Depends(get_db)):
    """ملف إنجاز للطباعة أو الحفظ PDF: الحالات التي حلّها الطالب بتعليله ودرجاته وملاحظات مدرّسه، ونتائج الدروس.
    للطالب نفسه فقط."""
    from marsad.models.reports import Submission

    ctx = ex.context(db)
    parts = []
    for c in db.scalars(select(TrainingClass).join(ClassMember, ClassMember.class_id == TrainingClass.id).where(ClassMember.user_id == user.id)):
        for a in db.scalars(select(Assignment).where(Assignment.class_id == c.id, Assignment.published.is_(True)).order_by(Assignment.id)):
            mine = list(db.scalars(select(AssignmentAnswer).where(AssignmentAnswer.assignment_id == a.id, AssignmentAnswer.user_id == user.id)))
            for x in mine:
                e = db.get(Exercise, x.exercise_id)
                r = x.response or {}
                score = f"{core.answer_total(x, a.rubric):g} من {core.rubric_total(a.rubric):g}" if x.graded_at else "بانتظار التصحيح"
                crit = "".join(f"<li>{escape(k['name'])}: {float((x.scores or {}).get(k['key'], 0)):g} من {k['max']:g}</li>" for k in a.rubric) if x.graded_at else ""
                parts.append(f"""<section><h3>{escape(e.title if e else 'تمرين')}</h3><p class="m">صف «{escape(c.name)}» · واجب «{escape(a.title)}» · {ex.fmt_date(x.submitted_at, ctx.tz)}</p>
<p><b>حكمي:</b> {escape(r.get('label', ''))} · <b>درجة الدليل:</b> {escape(r.get('grade', ''))} · <b>الدرجة:</b> {score}</p>
<p><b>تعليلي:</b> {escape(r.get('reasoning', '') or '—')}</p>{f'<ul>{crit}</ul>' if crit else ''}
{f'<p><b>ملاحظة المدرّس:</b> {escape(x.comment)}</p>' if x.graded_at and x.comment else ''}</section>""")
    for s_ in db.scalars(select(Submission).where(Submission.user_id == user.id).order_by(Submission.id)):
        e = db.get(Exercise, s_.exercise_id)
        r = s_.response or {}
        parts.append(f"""<section><h3>{escape(e.title if e else 'تمرين')}</h3><p class="m">تمرين حر · المحاولة {s_.attempt} · {ex.fmt_date(s_.created_at, ctx.tz)}</p>
<p><b>حكمي:</b> {escape(r.get('label', ''))} · <b>درجة الدليل:</b> {escape(r.get('grade', ''))} · <b>الدرجة:</b> {training.final_score(s_):g} من 100</p>
<p><b>تعليلي:</b> {escape(r.get('reasoning', '') or '—')}</p></section>""")
    prog = lessons.progress(db, user)
    les = "".join(f"<li>{escape(d['title'])}: {'نجح' if prog.get(d['key']) and prog[d['key']].passed_at else 'لم ينجح بعد'}"
                  f" ({(prog[d['key']].best_first or 0) if d['key'] in prog else 0} من {len(d['practice'])} من أول محاولة)</li>"
                  for d in lessons.catalog(db, user) if d["key"] in prog)
    from marsad.classroom.glossary import glossary

    rubric = "".join(f"<li>{escape(r['name'])}</li>" for r in core.RUBRIC_TEMPLATES["ifcn"]["rubric"])
    name = escape((user.full_name or "").strip() or user.email.split("@")[0])
    script = ("<script>window.addEventListener('load',function(){setTimeout(function(){window.print()},200)})</script>") if auto else ""
    body = f"""<div class="bar"><button type="button" onclick="window.print()">اطبع أو احفظ PDF</button></div>
<div class="need" style="max-width:820px;text-align:right"><div class="brand">مرصد التحقق</div><h2>ملف إنجاز: {name}</h2>
<p class="m">الحالات التي حللتها بتعليلي ودرجاتي. المعايير المهنية التي يُقاس بها العمل: </p><ul>{rubric}</ul>
<h3>الدروس</h3><ul>{les or '<li>لم تبدأ الدروس بعد.</li>'}</ul><h3>الحالات</h3>{''.join(parts) or '<p>لم تحل حالات بعد.</p>'}
<p class="m">{escape(glossary()['rule'])}</p></div>{script}"""
    return _page(f"ملف إنجاز — {name}", body, ex.PRINT_CSP)


@router.get("/classroom/rubric-templates")
def rubric_templates(_: User = Depends(require("classes.teach"))):
    """معايير جاهزة للواجب: الافتراضية، ومعايير التحقق المهني (الحياد وشفافية المصادر والمنهج والتصحيح)."""
    return {k: v for k, v in core.RUBRIC_TEMPLATES.items()}
