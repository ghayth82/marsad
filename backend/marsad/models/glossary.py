"""قاموس المصطلحات لغرفة الأخبار: ما لا يُترجم، والمصطلح المفضّل، وتوجيهات الأسلوب، لكل زوج لغات.

يختلف عن «سلم الأحكام» في التدريب (classroom/glossary.py): هذا يُرسل مع تعليمات الترجمة والعربيزي.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from marsad.db import Base, UTCDateTime, utcnow


class GlossaryTerm(Base):
    __tablename__ = "glossary_terms"

    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(12))  # keep | prefer | style
    source_lang: Mapped[str] = mapped_column(String(10), default="*")  # ar | en | fr | arabizi | *
    target_lang: Mapped[str] = mapped_column(String(10), default="*")  # ar | en | fr | *
    source_term: Mapped[str] = mapped_column(String(300), default="")
    target_term: Mapped[str] = mapped_column(String(300), default="")  # المصطلح المفضّل، أو نص التوجيه (style)
    note: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(12), default="proposed", index=True)  # proposed | approved | rejected
    proposed_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    approved_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
