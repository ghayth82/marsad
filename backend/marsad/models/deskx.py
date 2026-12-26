"""أدوات المكتب الجديدة (24 ديسمبر 2026، المساء): مكتب الانتخابات، المخاطر القانونية، الحدث الجاري، صفحة «كيف تحققنا».

- speaker_profiles / speaker_links: صاحب الادّعاء مربوط بكيان (مرشح، نائب، وزير...) بدائرته وقائمته. سجل داخلي فقط:
  لا لوحة نتائج علنية لأي متحدث.
- legal_risks: إنذارات وشكاوى ومراجعة محامٍ لكل شائعة أو تحقيق، و«حفظ قانوني» يوقف كل حذف تلقائي ما دام مفتوحًا.
- crisis_events / crisis_links / crisis_entries: «حدث جارٍ» يجمع الشائعات والمواد والبلاغات والوسائط لحدث واحد،
  بملخص «ما نعرفه / ما لم يُتحقق منه بعد» وصفحة عامة متجددة لا يظهر فيها إلا ما اعتمده المحرّر.
- verdict_pages: صفحة عامة اختيارية «كيف تحققنا» لكل حكم منشور، برابط لا يُخمَّن، تُسحب بضغطة.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import JSON, Boolean, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from marsad.db import Base, UTCDateTime, utcnow


class SpeakerProfile(Base):
    __tablename__ = "speaker_profiles"

    id: Mapped[int] = mapped_column(primary_key=True)
    entity_id: Mapped[int] = mapped_column(ForeignKey("entities.id", ondelete="CASCADE"), unique=True, index=True)
    role: Mapped[str] = mapped_column(String(40), default="")  # مرشح | نائب | وزير | مسؤول | حزب | أخرى
    district: Mapped[str] = mapped_column(String(200), default="")
    list_name: Mapped[str] = mapped_column(String(200), default="")
    note: Mapped[str] = mapped_column(Text, default="")
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class SpeakerLink(Base):
    __tablename__ = "speaker_links"

    id: Mapped[int] = mapped_column(primary_key=True)
    claim_id: Mapped[int] = mapped_column(ForeignKey("claims.id", ondelete="CASCADE"), unique=True, index=True)
    entity_id: Mapped[int] = mapped_column(ForeignKey("entities.id", ondelete="CASCADE"), index=True)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class LegalRisk(Base):
    __tablename__ = "legal_risks"

    id: Mapped[int] = mapped_column(primary_key=True)
    claim_id: Mapped[int | None] = mapped_column(ForeignKey("claims.id", ondelete="CASCADE"), nullable=True, index=True)
    case_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    kind: Mapped[str] = mapped_column(String(16), default="notice")  # notice | complaint | review | note
    title: Mapped[str] = mapped_column(String(300), default="")
    details: Mapped[str] = mapped_column(Text, default="")
    received_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    file_path: Mapped[str] = mapped_column(String(500), default="")
    file_name: Mapped[str] = mapped_column(String(300), default="")
    sha256: Mapped[str] = mapped_column(String(64), default="")
    review: Mapped[str] = mapped_column(String(12), default="")  # "" | requested | done
    review_note: Mapped[str] = mapped_column(Text, default="")
    hold: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[str] = mapped_column(String(10), default="open", index=True)  # open | closed
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    closed_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    closed_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)


class CrisisEvent(Base):
    __tablename__ = "crisis_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(300))
    kind: Mapped[str] = mapped_column(String(20), default="other")  # disaster | war | storm | quake | other
    status: Mapped[str] = mapped_column(String(10), default="active", index=True)  # active | closed
    known: Mapped[str] = mapped_column(Text, default="")
    unknown: Mapped[str] = mapped_column(Text, default="")
    # «ما نعرفه / ما لم يُتحقق منه» كما اعتمده محرّر للصفحة العامة: {known, unknown, by, at} (r5 B9، 0033)
    public_summary: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    public_token: Mapped[str | None] = mapped_column(String(64), nullable=True, unique=True)
    # قواعد الجمع التلقائي (0043): {keywords: [...], places: [...], since: ISO}؛ ما يطابقها يُقترح للإضافة بضغطة، لا يُضاف وحده
    rules: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    closed_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)


class CrisisLink(Base):
    __tablename__ = "crisis_links"
    __table_args__ = (UniqueConstraint("event_id", "kind", "ref_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    event_id: Mapped[int] = mapped_column(ForeignKey("crisis_events.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(10))  # claim | item | tip | media | case
    ref_id: Mapped[int] = mapped_column(Integer)
    note: Mapped[str] = mapped_column(String(500), default="")
    added_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    added_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class CrisisEntry(Base):
    __tablename__ = "crisis_entries"

    id: Mapped[int] = mapped_column(primary_key=True)
    event_id: Mapped[int] = mapped_column(ForeignKey("crisis_events.id", ondelete="CASCADE"), index=True)
    text: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(10), default="draft")  # draft | approved | withdrawn
    author_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    approved_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class VerdictPage(Base):
    __tablename__ = "verdict_pages"

    id: Mapped[int] = mapped_column(primary_key=True)
    claim_id: Mapped[int] = mapped_column(ForeignKey("claims.id", ondelete="CASCADE"), index=True)
    verdict_id: Mapped[int | None] = mapped_column(ForeignKey("verdicts.id", ondelete="SET NULL"), nullable=True)
    token: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    status: Mapped[str] = mapped_column(String(10), default="active")  # active | revoked
    views: Mapped[int] = mapped_column(Integer, default=0)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    revoked_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    revoked_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
