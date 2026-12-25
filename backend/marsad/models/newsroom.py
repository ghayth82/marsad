"""إدارة غرفة الأخبار (25 ديسمبر 2026، الجولة الثالثة): المشاريع والمنح، المكاتب، المناوبات وتسليمها،
مسارات تدريب الفريق، وتحالف المراصد الشريكة («نعمل عليها»).

- projects / project_links: مشروع ممول (اسمه وممولُه ومدته) تُوسم به الشائعات والحملات والصفوف والنشرات،
  ويُستخرج منه «تقرير المشروع». اسم الممول داخلي ما لم يُكتب في صفحة الشفافية.
- desks / desk_members: مكتب (لغة، أعضاء، معتمدون، مهل) لغرف الأخبار متعددة المكاتب واللغات. الرؤية تبقى للمؤسسة كلها.
- shift_slots: جدول المناوبة الأسبوعي والإجازات. المناوب الآن تصله التنبيهات العاجلة حتى في ساعات هدوئه.
- handoffs: تسليم المناوبة: ما بقي مفتوحًا عند المسلِّم وملاحظته، و«استلمتُ» من المستلم.
- staff_training: ما أتمّه كل موظف من مسار تدريبه («مسار الصحفي» و«مسار المحرّر») ورقم شهادته.
- coalition_items: «نعمل عليها»: نص شائعة (بعد فحص الخصوصية، دون أي رابط بتحقيق) نشاركه مع شركاء مختارين،
  وما يصلنا منهم. لا شيء يتغيّر تلقائيًا؛ الخلاف يُعرض على الصحفي.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import JSON, Boolean, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from marsad.db import Base, UTCDateTime, utcnow


class Project(Base):
    __tablename__ = "projects"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    funder: Mapped[str] = mapped_column(String(200), default="")
    starts_on: Mapped[str] = mapped_column(String(10), default="")  # YYYY-MM-DD
    ends_on: Mapped[str] = mapped_column(String(10), default="")
    rules: Mapped[dict] = mapped_column(JSON, default=dict)  # {"topics": [...], "tags": [...], "desk_id": n}
    note: Mapped[str] = mapped_column(Text, default="")
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class ProjectLink(Base):
    __tablename__ = "project_links"
    __table_args__ = (UniqueConstraint("project_id", "kind", "target_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(16), index=True)  # claim | campaign | class | bulletin
    target_id: Mapped[int] = mapped_column(Integer, index=True)
    auto: Mapped[bool] = mapped_column(Boolean, default=False)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class Desk(Base):
    __tablename__ = "desks"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    lang: Mapped[str] = mapped_column(String(5), default="")  # ar | en | "" (أي لغة)
    rules: Mapped[dict] = mapped_column(JSON, default=dict)  # {"topics": [...]} للإسناد التلقائي
    sla: Mapped[dict] = mapped_column(JSON, default=dict)  # مهل المكتب بالساعات (فارغ = مهل المؤسسة)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class DeskMember(Base):
    __tablename__ = "desk_members"
    __table_args__ = (UniqueConstraint("desk_id", "user_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    desk_id: Mapped[int] = mapped_column(ForeignKey("desks.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    approver: Mapped[bool] = mapped_column(Boolean, default=False)


class ShiftSlot(Base):
    __tablename__ = "shift_slots"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(8), default="slot")  # slot | leave
    weekday: Mapped[int] = mapped_column(Integer, default=0)  # 0 = الاثنين (Python)
    start_min: Mapped[int] = mapped_column(Integer, default=0)  # دقائق منذ منتصف الليل بتوقيت غرفة الأخبار
    end_min: Mapped[int] = mapped_column(Integer, default=0)  # أقل من البداية = تمتد بعد منتصف الليل
    date_from: Mapped[str] = mapped_column(String(10), default="")  # للإجازة
    date_to: Mapped[str] = mapped_column(String(10), default="")
    note: Mapped[str] = mapped_column(String(300), default="")


class Handoff(Base):
    __tablename__ = "handoffs"

    id: Mapped[int] = mapped_column(primary_key=True)
    author_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    to_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    note: Mapped[str] = mapped_column(Text, default="")
    snapshot: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, index=True)
    received_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    received_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)


class StaffTraining(Base):
    __tablename__ = "staff_training"
    __table_args__ = (UniqueConstraint("user_id", "track", "step"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    track: Mapped[str] = mapped_column(String(20))  # journalist | editor
    step: Mapped[str] = mapped_column(String(40))  # مفتاح الخطوة، أو "done" لإتمام المسار
    done_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    cert_no: Mapped[str] = mapped_column(String(40), default="")


class CoalitionItem(Base):
    __tablename__ = "coalition_items"

    id: Mapped[int] = mapped_column(primary_key=True)
    direction: Mapped[str] = mapped_column(String(4), index=True)  # out | in
    claim_id: Mapped[int | None] = mapped_column(ForeignKey("claims.id", ondelete="CASCADE"), nullable=True, index=True)
    feed_id: Mapped[int | None] = mapped_column(ForeignKey("partner_feeds.id", ondelete="CASCADE"), nullable=True, index=True)
    ext_id: Mapped[str] = mapped_column(String(300), default="")
    text: Mapped[str] = mapped_column(Text, default="")
    norm: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(12), default="working")  # working | done | withdrawn
    shared_with: Mapped[list] = mapped_column(JSON, default=list)  # معرّفات PartnerFeed
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
