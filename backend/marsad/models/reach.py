"""الوصول والتفاعل وقدرات تحقق جديدة (25 ديسمبر 2026، الجولة الثالثة).

- reach_counts: أعداد مجمّعة لكل صفحة عامة في اليوم (مشاهدة، «ساعدني»، قناة الوصول، مشاركة...). لا صف لكل زائر:
  لا عنوان ولا ملف تعريف ولا بصمة جهاز (قانون حماية البيانات الأردني بالتصميم).
- prebunks: «تنبيه مسبق» (توقّعوا هذه الشائعة): مسودة يكتبها الصحفي أو تُبنى من موسم متوقع، يعتمدها محرّر، ولها صفحة عامة.
- card_codes: «رمز التحقق» على كل بطاقة نتيجة نُزّلت، تفحصه صفحة /public/check فيعرف القارئ أن البطاقة صادرة عن الجهة.
- audio_sources: «بث صوتي» (بودكاست أو بث إذاعي/مباشر) يُفرَّغ على الجهاز في جلسة مباشرة.
- osm_features: معالم من مستخرج OpenStreetMap يستورده المدير (اختياري) للبحث عن موقع صورة بمعالمها.
- site_signals: معرّفات التحليلات والإعلانات والتحقق في صفحات المواقع الرئيسية (مؤشر داخلي على «مواقع يديرها الطرف نفسه؟»).
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import JSON, Boolean, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from marsad.db import Base, UTCDateTime, utcnow


class ReachCount(Base):
    __tablename__ = "reach_counts"
    __table_args__ = (UniqueConstraint("day", "scope", "ref", "metric", name="uq_reach_counts"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    day: Mapped[str] = mapped_column(String(10), index=True)  # yyyy-mm-dd بتوقيت غرفة الأخبار
    scope: Mapped[str] = mapped_column(String(16))  # verdict | live | prebunk | about | search | check
    ref: Mapped[int] = mapped_column(Integer, default=0)  # رقم الشائعة أو الحدث أو التنبيه
    metric: Mapped[str] = mapped_column(String(24))  # view | helpful_yes | helpful_no | where_wa ... | via_wa ... | share_wa ...
    n: Mapped[int] = mapped_column(Integer, default=0)


class Prebunk(Base):
    __tablename__ = "prebunks"

    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(200))
    technique: Mapped[str] = mapped_column(String(24), default="")
    season_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    text: Mapped[str] = mapped_column(Text, default="")  # الحقيقة أولًا: ما نتوقعه وكيف تتحقق
    tip: Mapped[str] = mapped_column(Text, default="")  # «كيف تتحقق بنفسك في دقيقة»
    sources: Mapped[list] = mapped_column(JSON, default=list)  # [claim_id] من أحكام سابقة معتمدة
    status: Mapped[str] = mapped_column(String(10), default="draft")  # draft | approved | withdrawn
    token: Mapped[str | None] = mapped_column(String(64), unique=True, nullable=True)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    approved_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class CardCode(Base):
    __tablename__ = "card_codes"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(12), unique=True, index=True)
    claim_id: Mapped[int] = mapped_column(ForeignKey("claims.id", ondelete="CASCADE"), index=True)
    verdict_id: Mapped[int | None] = mapped_column(ForeignKey("verdicts.id", ondelete="SET NULL"), nullable=True)
    size: Mapped[str] = mapped_column(String(10), default="square")
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class AudioSource(Base):
    __tablename__ = "audio_sources"

    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(200))
    url: Mapped[str] = mapped_column(String(1000))
    kind: Mapped[str] = mapped_column(String(10), default="podcast")  # podcast | stream
    windows: Mapped[str] = mapped_column(String(100), default="")  # «07:00-10:00» بتوقيت غرفة الأخبار (للبث)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    seen: Mapped[list] = mapped_column(JSON, default=list)  # معرّفات الحلقات التي فُرّغت
    last_run: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    last_error: Mapped[str] = mapped_column(String(300), default="")
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class OsmFeature(Base):
    __tablename__ = "osm_features"

    id: Mapped[int] = mapped_column(primary_key=True)
    osm_id: Mapped[str] = mapped_column(String(24), default="")
    kind: Mapped[str] = mapped_column(String(24), index=True)
    name: Mapped[str] = mapped_column(String(200), default="")
    lat: Mapped[float] = mapped_column(Float, index=True)
    lon: Mapped[float] = mapped_column(Float)


class SiteSignal(Base):
    __tablename__ = "site_signals"
    __table_args__ = (UniqueConstraint("outlet_id", "kind", "value", name="uq_site_signals"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    outlet_id: Mapped[int] = mapped_column(ForeignKey("outlets.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(16))  # ga | gtm | adsense | pixel | verify | cert
    value: Mapped[str] = mapped_column(String(200), index=True)
    seen_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
