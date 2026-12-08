"""الحملات المنسّقة: مجموعات مواد متقاربة نصًا نشرتها حسابات أو جهات مختلفة خلال نافذة قصيرة.

كل مجموعة «مؤشر» يُعرض على الصحفي بنصها وحساباتها وتوقيتها، والقرار له (فحص، تجاهل، فتح ادّعاء).
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import JSON, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from marsad.db import Base, UTCDateTime, utcnow


class Campaign(Base):
    __tablename__ = "campaigns"

    id: Mapped[int] = mapped_column(primary_key=True)
    first_item_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)  # أول ما نُشر (يميّز المجموعة عند إعادة الكشف)
    text: Mapped[str] = mapped_column(Text, default="")  # النص المشترك كما ورد في أول مادة
    item_ids: Mapped[list] = mapped_column(JSON, default=list)
    items: Mapped[list] = mapped_column(JSON, default=list)  # [{id, account, outlet, title, url, time, similarity}]
    accounts: Mapped[list] = mapped_column(JSON, default=list)
    first_account: Mapped[str] = mapped_column(String(300), default="")
    first_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True, index=True)
    last_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    size: Mapped[int] = mapped_column(Integer, default=0)
    similarity: Mapped[float] = mapped_column(Float, default=0.0)  # أدنى تشابه بين المواد وأول مادة (0–1)
    status: Mapped[str] = mapped_column(String(12), default="new", index=True)  # new | reviewed | dismissed
    note: Mapped[str] = mapped_column(Text, default="")
    claim_id: Mapped[int | None] = mapped_column(ForeignKey("claims.id", ondelete="SET NULL"), nullable=True)
    reviewed_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    params: Mapped[dict] = mapped_column(JSON, default=dict)  # النافذة والحد الأدنى وقت الكشف
    detected_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, index=True)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
