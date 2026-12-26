"""العمل التحريري (Q2، 0043): دمج شائعتين مع إمكانية فكّه، وسجل النشر (متى وأين نُشر الحكم).

- الدمج لا يحذف شيئًا: الأدلة والأحكام والروايات والملاحظات تنتقل إلى الشائعة الباقية، والمدموجة تبقى صفًّا بحالة «merged»
  يُحوَّل رابطها إلى الباقية. moved يحفظ ما نُقل بأرقامه وحالاته السابقة، فيُفكّ الدمج خلال سبعة أيام كما كان.
- النشر حدث: القناة والرابط (اختياري لواتساب والتلفزيون) والوقت ومن سجّله. يُحسب منه «زمن النشر»، وعند التصحيح
  تظهر القنوات التي خرج إليها الحكم القديم.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import JSON, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from marsad.db import Base, UTCDateTime, utcnow


class ClaimMerge(Base):
    __tablename__ = "claim_merges"

    id: Mapped[int] = mapped_column(primary_key=True)
    survivor_id: Mapped[int] = mapped_column(ForeignKey("claims.id", ondelete="CASCADE"), index=True)
    merged_id: Mapped[int] = mapped_column(ForeignKey("claims.id", ondelete="CASCADE"), index=True)
    moved: Mapped[dict] = mapped_column(JSON, default=dict)
    note: Mapped[str] = mapped_column(Text, default="")
    by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, index=True)
    undone_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    undone_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)


class Publication(Base):
    __tablename__ = "publications"

    id: Mapped[int] = mapped_column(primary_key=True)
    claim_id: Mapped[int] = mapped_column(ForeignKey("claims.id", ondelete="CASCADE"), index=True)
    verdict_id: Mapped[int | None] = mapped_column(ForeignKey("verdicts.id", ondelete="SET NULL"), nullable=True, index=True)
    channel: Mapped[str] = mapped_column(String(20), default="site")  # site | whatsapp | x | facebook | instagram | telegram | tv | radio | other
    url: Mapped[str] = mapped_column(String(1000), default="")
    note: Mapped[str] = mapped_column(String(500), default="")
    at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, index=True)  # وقت النشر الفعلي كما سجّله الصحفي
    by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    meta: Mapped[dict | None] = mapped_column(JSON, nullable=True, default=dict)

