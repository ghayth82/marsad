"""قدرات جديدة (24 ديسمبر 2026): المطابقة بالمعنى، حماية البيانات الشخصية، الجلسة المباشرة، أرشيف الشركاء.

- text_vectors: متجه المعنى لكل ادّعاء (أو حكم شريك) من نموذج تضمين محلي اختياري. يُحفظ بايتات float32 في كل قاعدة؛
  المقارنة بـ numpy (الأعداد هنا آلاف لا ملايين، فلا حاجة إلى pgvector الآن).
- dsr_requests / breach_incidents: سجل طلبات أصحاب البيانات وحوادث التسرّب (قانون حماية البيانات الشخصية الأردني 2023).
- live_sessions / live_segments: جلسة مباشرة تُفرَّغ قطعًا، وكل جملة بدرجة «جدارة التحقق» وأسبابها.
- partner_feeds / partner_verdicts: أحكام معتمدة من مراصد شريكة (ClaimReview)، تظهر «حكم من مرصد شريك» لا حكمًا لنا.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import JSON, Boolean, Float, ForeignKey, Integer, LargeBinary, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from marsad.db import Base, UTCDateTime, utcnow


class TextVector(Base):
    __tablename__ = "text_vectors"
    __table_args__ = (UniqueConstraint("kind", "ref_id", "model"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(12), index=True)  # claim | partner
    ref_id: Mapped[int] = mapped_column(Integer, index=True)
    model: Mapped[str] = mapped_column(String(80))
    dim: Mapped[int] = mapped_column(Integer)
    vec: Mapped[bytes] = mapped_column(LargeBinary)
    text_sha: Mapped[str] = mapped_column(String(64), default="")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class DataSubjectRequest(Base):
    """طلب صاحب بيانات: اطلاع أو تصحيح أو محو أو اعتراض، بموعده وسجل ما تم فيه."""

    __tablename__ = "dsr_requests"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(12), unique=True, index=True)
    kind: Mapped[str] = mapped_column(String(16))  # access | rectification | erasure | objection
    subject_name: Mapped[str] = mapped_column(String(300))
    subject_contact: Mapped[str] = mapped_column(String(300), default="")
    identifiers: Mapped[list] = mapped_column(JSON, default=list)  # أسماء وأرقام وبريد يُبحث بها في البيانات
    details: Mapped[str] = mapped_column(Text, default="")
    received_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    due_at: Mapped[datetime] = mapped_column(UTCDateTime, index=True)
    status: Mapped[str] = mapped_column(String(12), default="open", index=True)  # open | in_progress | done | rejected
    log: Mapped[list] = mapped_column(JSON, default=list)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    closed_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)


class BreachIncident(Base):
    """حادثة تسرّب أو اختراق: قائمة الخطوات وساعتا 24 و72 ساعة من اكتشافها."""

    __tablename__ = "breach_incidents"

    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(300))
    description: Mapped[str] = mapped_column(Text, default="")
    discovered_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    status: Mapped[str] = mapped_column(String(12), default="open")  # open | contained | closed
    checklist: Mapped[dict] = mapped_column(JSON, default=dict)  # مفتاح الخطوة ← {done_at, by}
    authority_notified_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    subjects_notified_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    notes: Mapped[str] = mapped_column(Text, default="")
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class LiveSession(Base):
    __tablename__ = "live_sessions"

    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(300), default="")
    source: Mapped[str] = mapped_column(String(10), default="mic")  # mic | url | file
    url: Mapped[str] = mapped_column(String(1000), default="")
    status: Mapped[str] = mapped_column(String(10), default="live")  # live | ended
    meta: Mapped[dict] = mapped_column(JSON, default=dict)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, index=True)
    ended_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)


class LiveSegment(Base):
    __tablename__ = "live_segments"

    id: Mapped[int] = mapped_column(primary_key=True)
    session_id: Mapped[int] = mapped_column(ForeignKey("live_sessions.id", ondelete="CASCADE"), index=True)
    seq: Mapped[int] = mapped_column(Integer, default=0)
    start: Mapped[float] = mapped_column(Float, default=0.0)
    end: Mapped[float] = mapped_column(Float, default=0.0)
    text: Mapped[str] = mapped_column(Text, default="")
    reasons: Mapped[list] = mapped_column(JSON, default=list)
    score: Mapped[float] = mapped_column(Float, default=0.0)
    claim_id: Mapped[int | None] = mapped_column(ForeignKey("claims.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class PartnerFeed(Base):
    __tablename__ = "partner_feeds"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    url: Mapped[str] = mapped_column(String(1000), default="")  # فارغ = استيراد من ملف
    token_enc: Mapped[str | None] = mapped_column(Text, nullable=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    last_fetched_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    last_status: Mapped[str] = mapped_column(String(300), default="")
    count: Mapped[int] = mapped_column(Integer, default=0)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class PartnerVerdict(Base):
    __tablename__ = "partner_verdicts"
    __table_args__ = (UniqueConstraint("feed_id", "ext_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    feed_id: Mapped[int] = mapped_column(ForeignKey("partner_feeds.id", ondelete="CASCADE"), index=True)
    ext_id: Mapped[str] = mapped_column(String(300))
    claim_text: Mapped[str] = mapped_column(Text)
    norm: Mapped[str] = mapped_column(Text, default="")
    label: Mapped[str] = mapped_column(String(40), default="")
    url: Mapped[str] = mapped_column(String(1000), default="")
    reviewed_at: Mapped[str] = mapped_column(String(40), default="")
    partner: Mapped[str] = mapped_column(String(200), default="")
    data: Mapped[dict] = mapped_column(JSON, default=dict)
    imported_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
