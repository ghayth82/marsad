"""المرصد العام (إضافات 8 ديسمبر، الفريق ز5): النشرة الأسبوعية، مكان الادّعاء وموضوعه، قواعد المواسم، «كيف تحققنا»."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import JSON, Boolean, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from marsad.db import Base, UTCDateTime, utcnow


class Bulletin(Base):
    """نشرة الشائعات الأسبوعية: مسودة تُنشأ تلقائيًا أو بضغطة، يحررها المحرر ويعتمدها. لا تُنشر وحدها أبدًا.
    الأقسام: [{"key", "title", "body"}] نص بسيط (سطر يبدأ بـ «- » بند قائمة، و**عريض**)."""

    __tablename__ = "bulletins"

    id: Mapped[int] = mapped_column(primary_key=True)
    period_start: Mapped[datetime] = mapped_column(UTCDateTime)
    period_end: Mapped[datetime] = mapped_column(UTCDateTime, index=True)
    local_date: Mapped[str] = mapped_column(String(10), index=True)  # يوم الإنشاء بالتوقيت المحلي، لمنع التكرار التلقائي
    title: Mapped[str] = mapped_column(String(300), default="")
    sections: Mapped[list] = mapped_column(JSON, default=list)
    data: Mapped[dict] = mapped_column(JSON, default=dict)  # ما بُنيت منه المسودة (أرقام الادّعاءات والأعداد)
    status: Mapped[str] = mapped_column(String(10), default="draft", index=True)  # draft | approved
    auto: Mapped[bool] = mapped_column(Boolean, default=False)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    updated_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    approved_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    # عدّاد بسيط للصفحة العامة: رقمان فقط، دون ملفات تعريف ولا أي بيانات عن الزائر
    views: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    shares: Mapped[int] = mapped_column(Integer, default=0, server_default="0")


class ClaimPlace(Base):
    """محافظة الادّعاء وموضوعه: اقتراح آلي من النص، ويحددهما الصحفي فيصير اختياره هو المعتمد."""

    __tablename__ = "claim_places"

    claim_id: Mapped[int] = mapped_column(ForeignKey("claims.id", ondelete="CASCADE"), primary_key=True)
    governorate: Mapped[str] = mapped_column(String(20), default="", index=True)  # فارغ: غير محدد
    topic: Mapped[str] = mapped_column(String(20), default="", index=True)
    auto_governorate: Mapped[str] = mapped_column(String(20), default="")
    auto_topic: Mapped[str] = mapped_column(String(20), default="")
    matched: Mapped[dict] = mapped_column(JSON, default=dict)  # الكلمات التي بُني عليها الاقتراح
    manual: Mapped[bool] = mapped_column(Boolean, default=False)
    # كل المحافظات التي يذكرها الادّعاء («معان والعقبة»): يُحسب في كل واحدة منها؛ governorate أولها
    governorates: Mapped[list] = mapped_column(JSON, default=list, server_default="[]")
    # تصنيف شهري مقارن: الموضوع العام، نوع المصدر، المنشأ. اقتراح آلي يغيّره الصحفي (manual_dims)
    dims: Mapped[dict] = mapped_column(JSON, default=dict, server_default="{}")
    set_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class SeasonRule(Base):
    """قاعدة موسمية للتحذير المبكر. window: {"type": "months", "months": [6, 1]}
    · {"type": "month_edges", "before": 3, "after": 3} · {"type": "hijri", "months": [9], "days": [[10, 1, 4], [12, 9, 13]]}
    · {"type": "dates", "ranges": [{"from": "2027-02-07", "to": "2027-03-10"}]} (ويُضاف لأي نوع ranges يحددها المحرر)."""

    __tablename__ = "season_rules"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    window: Mapped[dict] = mapped_column(JSON, default=dict)
    topics: Mapped[list] = mapped_column(JSON, default=list)
    keywords: Mapped[list] = mapped_column(JSON, default=list)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    seeded: Mapped[str] = mapped_column(String(30), default="")  # مفتاح القاعدة الجاهزة (لا تُعاد إن حذفها المحرر)
    last_alert_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    updated_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class VerificationNote(Base):
    """«كيف تحققنا»: شرح مبسّط لحكم معتمد واحد. القالب دائمًا، وصياغة المساعد إن طُلبت؛ لا يُستعمل خارج البطاقة قبل اعتماده."""

    __tablename__ = "verification_notes"

    id: Mapped[int] = mapped_column(primary_key=True)
    claim_id: Mapped[int] = mapped_column(ForeignKey("claims.id", ondelete="CASCADE"), index=True)
    verdict_id: Mapped[int] = mapped_column(ForeignKey("verdicts.id", ondelete="CASCADE"), unique=True)
    text: Mapped[str] = mapped_column(Text, default="")
    template_text: Mapped[str] = mapped_column(Text, default="")
    source: Mapped[str] = mapped_column(String(10), default="template")  # template | assistant | manual
    batch_id: Mapped[int | None] = mapped_column(Integer, nullable=True)  # طلب المساعد الذكي الأخير
    status: Mapped[str] = mapped_column(String(10), default="draft")  # draft | approved
    updated_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    approved_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
