"""الصفوف الدراسية والواجبات والدروس التفاعلية والتحدي الأسبوعي.

كل ما هنا بيئة تدريب منفصلة: لا يقرأ من جداول الادّعاءات والأحكام ولا يكتب فيها، ولا يدخل البحث
ولا التقارير ولا الإحصاءات ولا تقييم المواقع. التمارين نفسها في جدول exercises (models/reports.py).
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import false as sa_false
from sqlalchemy import JSON, Boolean, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from marsad.db import Base, UTCDateTime, utcnow


class TrainingClass(Base):
    """صف يديره مدرّس، يدخله الطلاب برمز انضمام."""

    __tablename__ = "training_classes"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    join_code: Mapped[str] = mapped_column(String(12), unique=True, index=True)
    teacher_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    archived: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    # يوافق المدرّس على ذكر اسمه واسم الصف في شهادات طلابه
    cert_show_teacher: Mapped[bool] = mapped_column(Boolean, default=False, server_default=sa_false())
    # المحذوفات: يبقى المحذوف 30 يومًا ثم يُحذف نهائيًا (marsad.classroom.trash)
    deleted_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True, index=True)
    deleted_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)


class ClassMember(Base):
    __tablename__ = "class_members"
    __table_args__ = (UniqueConstraint("class_id", "user_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    class_id: Mapped[int] = mapped_column(ForeignKey("training_classes.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    show_name: Mapped[bool] = mapped_column(Boolean, default=False)  # الظهور باسمه في لوحة التحدي (باختياره)
    joined_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    # student = متدرّب يُصحَّح ويدخل الدرجات؛ observer = زميل أو موظف يتابع الصف ولا يدخل الدرجات ولا لوحة التحدي
    role: Mapped[str] = mapped_column(String(10), default="student", server_default="student")


class Assignment(Base):
    """واجب: تمارين بترتيب، وموعد تسليم، ومعايير تصحيح قابلة للتعديل."""

    __tablename__ = "assignments"

    id: Mapped[int] = mapped_column(primary_key=True)
    class_id: Mapped[int] = mapped_column(ForeignKey("training_classes.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(300))
    instructions: Mapped[str] = mapped_column(Text, default="")
    exercise_ids: Mapped[list] = mapped_column(JSON, default=list)
    rubric: Mapped[list] = mapped_column(JSON, default=list)  # [{"key", "name", "max", "auto": "verdict"|"evidence"|None}]
    due_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    published: Mapped[bool] = mapped_column(Boolean, default=False)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    deleted_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True, index=True)
    deleted_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    # الأدلة التي كشفها المدرّس لكل تمرين خطوةً بعد خطوة: {"<رقم التمرين>": عددها}
    released: Mapped[dict] = mapped_column(JSON, default=dict, server_default="{}")
    peer_review: Mapped[bool] = mapped_column(Boolean, default=False, server_default=sa_false())  # تقييم الزملاء للتعليل


class AssignmentAnswer(Base):
    """إجابة طالب عن تمرين واحد في واجب. تُستبدل بإجابة أحدث حتى يُصحَّح."""

    __tablename__ = "assignment_answers"
    __table_args__ = (UniqueConstraint("assignment_id", "user_id", "exercise_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    assignment_id: Mapped[int] = mapped_column(ForeignKey("assignments.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    exercise_id: Mapped[int] = mapped_column(ForeignKey("exercises.id", ondelete="CASCADE"))
    response: Mapped[dict] = mapped_column(JSON, default=dict)  # {"label", "grade", "reasoning"}
    scores: Mapped[dict] = mapped_column(JSON, default=dict)  # مفتاح المعيار ← الدرجة (الآلي يُملأ عند التسليم)
    comment: Mapped[str] = mapped_column(Text, default="")
    late: Mapped[bool] = mapped_column(Boolean, default=False)
    submitted_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    graded_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    graded_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    # صُحّحت ثم أُضيف إلى الواجب معيار يدوي: تبقى مصحّحة ومقفلة بدرجتها السابقة حتى يكمل المدرّس تصحيحها
    needs_regrade: Mapped[bool] = mapped_column(Boolean, default=False, server_default=sa_false())


class LessonProgress(Base):
    """تقدّم الطالب في درس واحد: إجابات التمرين، وموعد الإتمام."""

    __tablename__ = "lesson_progress"
    __table_args__ = (UniqueConstraint("user_id", "lesson_key"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    lesson_key: Mapped[str] = mapped_column(String(40))
    answers: Mapped[dict] = mapped_column(JSON, default=dict)  # رقم السؤال ← {"first": صح/خطأ في أول محاولة، "solved": bool}
    started_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    completed_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    # إعادة الدرس بأسئلة بديلة بعد 24 ساعة: رقم الجولة، ومتى بدأت، وأفضل نتيجة، ومتى نجح (2 من 3 من أول محاولة)
    round: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    round_started_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    best_first: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    passed_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    history: Mapped[list] = mapped_column(JSON, default=list, server_default="[]")  # [{"round", "first_try", "completed_at"}]


class WeeklyChallenge(Base):
    """تحدي الأسبوع لصف: تمرين يختاره المدرّس، أو يُختار عشوائيًا من البيئة التجريبية."""

    __tablename__ = "weekly_challenges"
    __table_args__ = (UniqueConstraint("class_id", "week"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    class_id: Mapped[int] = mapped_column(ForeignKey("training_classes.id", ondelete="CASCADE"), index=True)
    week: Mapped[str] = mapped_column(String(10))  # أول يوم في الأسبوع (الأحد) بالتوقيت المحلي: yyyy-mm-dd
    exercise_id: Mapped[int] = mapped_column(ForeignKey("exercises.id", ondelete="CASCADE"))
    chosen_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)  # فارغ = عشوائي
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class ChallengeEntry(Base):
    __tablename__ = "challenge_entries"
    __table_args__ = (UniqueConstraint("challenge_id", "user_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    challenge_id: Mapped[int] = mapped_column(ForeignKey("weekly_challenges.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    response: Mapped[dict] = mapped_column(JSON, default=dict)
    score: Mapped[float] = mapped_column(Float, default=0.0)
    submitted_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class Certificate(Base):
    """شهادة صادرة برقم تسلسلي يُتحقق منه في صفحة عامة: الاسم والتاريخ ونوع الشهادة فقط، دون أي بيانات شخصية أخرى."""

    __tablename__ = "certificates"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(20), unique=True, index=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    name: Mapped[str] = mapped_column(String(200))
    kind: Mapped[str] = mapped_column(String(20))  # completion | participation
    lessons: Mapped[list] = mapped_column(JSON, default=list)  # [{"key", "title", "first_try", "total"}]
    class_name: Mapped[str] = mapped_column(String(200), default="")
    teacher_name: Mapped[str] = mapped_column(String(200), default="")
    issued_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    revoked: Mapped[bool] = mapped_column(Boolean, default=False, server_default=sa_false())


class ClassInvite(Base):
    """دعوة إلى صف ببريد: لصاحب الحساب طلب انضمام يقبله أو يرفضه؛ وللبريد الجديد حساب لا يُنشأ إلا لنطاق يسمح به المدير
    أو بعد موافقته. الرد على المدرّس واحد في كل الحالات، فلا يكشف من له حساب ولا اسمه."""

    __tablename__ = "class_invites"

    id: Mapped[int] = mapped_column(primary_key=True)
    class_id: Mapped[int] = mapped_column(ForeignKey("training_classes.id", ondelete="CASCADE"), index=True)
    email: Mapped[str] = mapped_column(String(200), index=True)
    full_name: Mapped[str] = mapped_column(String(200), default="")
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    status: Mapped[str] = mapped_column(String(16), default="pending", index=True)  # pending | admin | accepted | declined | cancelled
    token: Mapped[str] = mapped_column(String(64), unique=True, index=True)  # رابط الدعوة الذي يرسله المدرّس بنفسه
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    decided_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)


class PeerReview(Base):
    """تقييم زميل لتعليل إجابة في واجب، بمعايير الواجب اليدوية. مجهول الطرفين لبعضهما؛ المدرّس يراه ويقرر."""

    __tablename__ = "peer_reviews"
    __table_args__ = (UniqueConstraint("answer_id", "reviewer_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    assignment_id: Mapped[int] = mapped_column(ForeignKey("assignments.id", ondelete="CASCADE"), index=True)
    answer_id: Mapped[int] = mapped_column(ForeignKey("assignment_answers.id", ondelete="CASCADE"), index=True)
    reviewer_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    scores: Mapped[dict] = mapped_column(JSON, default=dict)
    comment: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    submitted_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)


class HintUse(Base):
    """دليل كشفه الطالب بنفسه قبل أن يجيب (تلميح يكلّف نقاطًا). context: practice | assignment | challenge."""

    __tablename__ = "hint_uses"
    __table_args__ = (UniqueConstraint("user_id", "exercise_id", "context", "ref_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    exercise_id: Mapped[int] = mapped_column(ForeignKey("exercises.id", ondelete="CASCADE"))
    context: Mapped[str] = mapped_column(String(12))
    ref_id: Mapped[int] = mapped_column(Integer, default=0)  # رقم الواجب أو التحدي، 0 للتمرين الحر
    n: Mapped[int] = mapped_column(Integer, default=0)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class CustomLesson(Base):
    """درس كتبه المدير أو المدرّس، أو تعديل المدير لأحد الدروس الأصلية (المفتاح نفسه).

    scope: all = يراه الجميع (المدير وحده)؛ class = طلاب صفوف المدرّس المذكورة في class_ids.
    builtin_key: مفتاح الدرس الأصلي إن كان هذا تعديلًا له؛ hidden: الدرس الأصلي مخفي دون حذف.
    """

    __tablename__ = "custom_lessons"

    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(String(80), unique=True, index=True)
    builtin_key: Mapped[str | None] = mapped_column(String(80), nullable=True)
    scope: Mapped[str] = mapped_column(String(8), default="all")
    class_ids: Mapped[list] = mapped_column(JSON, default=list)
    data: Mapped[dict] = mapped_column(JSON, default=dict)
    hidden: Mapped[bool] = mapped_column(Boolean, default=False)
    owner_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    deleted_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True, index=True)
    deleted_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
