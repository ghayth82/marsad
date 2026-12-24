"""الخصوصية (0028): أرقام مرسلي رسائل واتساب الملصوقة، ومن يُسمح له برؤيتها.

قرار غيث (24 ديسمبر): المدير يختار طريقة الحفظ («لا يُحفظ» / «بصمة» / «يُحفظ مشفّرًا»، والافتراضي مشفّرًا ومخفيًا)،
ويختار منفصلًا من يرى الرقم المحفوظ (الافتراضي «لا أحد»)، ويمنح «رؤية أرقام المرسلين» لشخص أو دور بمدة اختيارية.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from marsad.db import Base, UTCDateTime, utcnow


class ClaimSender(Base):
    """مرسل رسالة واتساب ملصوقة في شائعة: بصمته (لمعرفة تكرار المرسل) والرقم نفسه مشفّرًا إن اختار المدير ذلك."""

    __tablename__ = "claim_senders"

    id: Mapped[int] = mapped_column(primary_key=True)
    claim_id: Mapped[int] = mapped_column(ForeignKey("claims.id", ondelete="CASCADE"), index=True)
    position: Mapped[int] = mapped_column(Integer, default=1)  # «المرسل 1»، «المرسل 2» في الرسالة نفسها
    sender_hash: Mapped[str] = mapped_column(String(64), default="", index=True)  # HMAC بمفتاح البرنامج
    sender_enc: Mapped[str | None] = mapped_column(Text, nullable=True)  # الرقم مشفّرًا، أو فارغ في وضع «بصمة»
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, index=True)


class SenderViewGrant(Base):
    """«رؤية أرقام المرسلين»: صلاحية خاصة لشخص (user) أو دور (role)، بمدة اختيارية."""

    __tablename__ = "sender_view_grants"

    id: Mapped[int] = mapped_column(primary_key=True)
    subject: Mapped[str] = mapped_column(String(8))  # user | role
    subject_id: Mapped[int] = mapped_column(Integer)
    expires_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    granted_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
