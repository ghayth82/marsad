"""المساعد الذكي: ما يُسمح له، ووكلاء التحقق، وخطط التحقق (26 ديسمبر 2026، مأخوذة من أفكار في opencode (MIT)).

- assistant_grants: موافقات الصحفي على طلبات المساعد: «مرة واحدة» (تُستهلك في أول استعمال خلال 15 دقيقة)
  و«دائمًا لهذا» (قاعدة شخصية تظهر في «تفضيلاتي» ويحذفها صاحبها). قواعد المدير نفسها في إعدادات البرنامج.
- verification_agents: وكلاء التحقق يكتبهم المدير في ملف نصي (markdown مع ترويسة)، محفوظون في القاعدة لا من مسار على القرص.
- verification_plans: «خطة تحقق» مقترحة على شائعة: خطوات مرتبة، كل خطوة أداة حقيقية في البرنامج. سجلّ داخلي لا يُنشر.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import JSON, Boolean, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from marsad.db import Base, UTCDateTime, utcnow


class AssistantGrant(Base):
    __tablename__ = "assistant_grants"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    action: Mapped[str] = mapped_column(String(32))
    resource: Mapped[str] = mapped_column(String(300))
    kind: Mapped[str] = mapped_column(String(8))  # once | always
    context: Mapped[dict] = mapped_column(JSON, default=dict)  # رقم الشائعة أو الخطة، اسم الوكيل
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    expires_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    used_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)


class VerificationAgent(Base):
    __tablename__ = "verification_agents"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(80), unique=True)
    description: Mapped[str] = mapped_column(String(400), default="")
    engine: Mapped[str] = mapped_column(String(120), default="")  # اسم محرك في «المساعد الذكي»، أو فارغ = الافتراضي
    mode: Mapped[str] = mapped_column(String(8), default="main")  # main (رئيسي) | helper (مساعد)
    steps: Mapped[int] = mapped_column(Integer, default=6)
    tools: Mapped[list] = mapped_column(JSON, default=list)
    rules: Mapped[list] = mapped_column(JSON, default=list)  # [{action, resource, effect}] تضيّق قواعد المدير ولا توسّعها
    instructions: Mapped[str] = mapped_column(Text, default="")
    source: Mapped[str] = mapped_column(Text, default="")  # نص الملف كما كتبه المدير
    enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    builtin: Mapped[bool] = mapped_column(Boolean, default=False)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)


class VerificationPlan(Base):
    __tablename__ = "verification_plans"

    id: Mapped[int] = mapped_column(primary_key=True)
    claim_id: Mapped[int] = mapped_column(ForeignKey("claims.id", ondelete="CASCADE"), index=True)
    agent_id: Mapped[int | None] = mapped_column(ForeignKey("verification_agents.id", ondelete="SET NULL"), nullable=True)
    agent_name: Mapped[str] = mapped_column(String(80), default="")
    batch_id: Mapped[int | None] = mapped_column(Integer, nullable=True)  # طلب المحركات الذي اقترح الخطة
    status: Mapped[str] = mapped_column(String(10), default="proposing")  # proposing | active | closed
    source: Mapped[str] = mapped_column(String(160), default="")  # المحرك الذي اختار الصحفي خطته، أو «خطة أساسية»
    steps: Mapped[list] = mapped_column(JSON, default=list)
    max_steps: Mapped[int] = mapped_column(Integer, default=8)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    chosen_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    chosen_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)
