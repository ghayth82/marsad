"""حساب مسبق للإحصاءات: ما يُستخرج من نص الخبر مرة واحدة بدل كل فتح لصفحة «الإحصاءات».

الصف صالح ما دامت بصمته تطابق بصمة نص الخبر (content_hash) وإصدار القواعد؛ وإن تغيّر النص أو القواعد
أُعيد حسابه. الصفحة لا تعتمد عليه وحده: ما لم يُحسب بعد يُحسب في وقته، فالأرقام صحيحة دائمًا.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from marsad.db import Base, UTCDateTime, utcnow


class ItemFacet(Base):
    __tablename__ = "item_facets"

    item_id: Mapped[int] = mapped_column(ForeignKey("items.id", ondelete="CASCADE"), primary_key=True)
    sig: Mapped[str] = mapped_column(String(80), default="")  # إصدار القواعد:بصمة النص
    govs: Mapped[str] = mapped_column(String(300), default="")  # المحافظات المذكورة مفصولة بـ «|»
    computed_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
