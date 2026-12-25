"""جودة التحليل العربي (0035): أرشيف أحكام منصات التحقق الأخرى، وأمثلة الفحص التي يضيفها الصحفي، وسجل تشغيل الفحص.

- FactcheckReview: حكم منشور لمنصة تحقق نرصدها (ClaimReview أو العنوان والفقرة الأولى)، يُقرأ دون شبكة في
  «هل تحقق منها أحد قبلي؟». داخلي فقط، ولا يُعاد نشره باسمنا.
- EvalExample: مثال يضيفه الصحفي من خطأ رآه («أضف كمثال للفحص»)، بعد تنقيته من بيانات الأشخاص، ويحذفه المدير.
- EvalRun: نتيجة كل تشغيل لصفحة «جودة التحليل العربي» (أرقام فقط، دون نصوص).
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import JSON, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from marsad.db import Base, UTCDateTime, utcnow


class FactcheckReview(Base):
    __tablename__ = "factcheck_reviews"

    id: Mapped[int] = mapped_column(primary_key=True)
    item_id: Mapped[int | None] = mapped_column(ForeignKey("items.id", ondelete="SET NULL"), nullable=True, index=True)
    outlet_id: Mapped[int | None] = mapped_column(ForeignKey("outlets.id", ondelete="SET NULL"), nullable=True, index=True)
    outlet_name: Mapped[str] = mapped_column(String(200), default="")
    claim_reviewed: Mapped[str] = mapped_column(Text, default="")
    rating_text: Mapped[str] = mapped_column(String(200), default="")  # textualRating كما كتبته المنصة
    label_suggested: Mapped[str] = mapped_column(String(20), default="")  # اقتراح فقط: false | misleading | ...
    url: Mapped[str] = mapped_column(String(1000), default="", index=True)
    author: Mapped[str] = mapped_column(String(200), default="")
    image_url: Mapped[str] = mapped_column(String(1000), default="")
    image_phash: Mapped[str] = mapped_column(String(32), default="", index=True)
    source: Mapped[str] = mapped_column(String(12), default="claimreview")  # claimreview | title
    sig: Mapped[str] = mapped_column(Text, default="")  # النص الموحّد باللهجات للمطابقة السريعة
    published_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, index=True)


class EvalExample(Base):
    __tablename__ = "eval_examples"

    id: Mapped[int] = mapped_column(primary_key=True)
    task: Mapped[str] = mapped_column(String(24), index=True)  # match | dates | worthiness | scan | entities | topic ...
    text: Mapped[str] = mapped_column(Text, default="")  # بعد scrub()
    expected: Mapped[dict] = mapped_column(JSON, default=dict)
    note: Mapped[str] = mapped_column(String(500), default="")
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, index=True)


class EvalRun(Base):
    __tablename__ = "eval_runs"

    id: Mapped[int] = mapped_column(primary_key=True)
    results: Mapped[dict] = mapped_column(JSON, default=dict)  # المهمة ← P/R/F1 وعدد الحالات (أرقام فقط)
    gold_version: Mapped[str] = mapped_column(String(40), default="")
    examples: Mapped[int] = mapped_column(Integer, default=0)  # عدد أمثلة غرفة الأخبار المشمولة
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, index=True)
