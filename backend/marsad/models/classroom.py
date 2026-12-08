"""الصفوف الدراسية والواجبات والدروس التفاعلية والتحدي الأسبوعي.

كل ما هنا بيئة تدريب منفصلة: لا يقرأ من جداول الادّعاءات والأحكام ولا يكتب فيها، ولا يدخل البحث
ولا التقارير ولا الإحصاءات ولا تقييم المواقع. التمارين نفسها في جدول exercises (models/reports.py).
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import false as sa_false
from sqlalchemy import JSON, Boolean, Float, ForeignKey, String, Text, UniqueConstraint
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


class ClassMember(Base):
    __tablename__ = "class_members"
    __table_args__ = (UniqueConstraint("class_id", "user_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    class_id: Mapped[int] = mapped_column(ForeignKey("training_classes.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    show_name: Mapped[bool] = mapped_column(Boolean, default=False)  # الظهور باسمه في لوحة التحدي (باختياره)
    joined_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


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
