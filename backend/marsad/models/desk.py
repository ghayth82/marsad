"""عمل الصحفي اليومي (الفريق ز3): دفتر المصادر البشرية، طلبات الحصول على المعلومات، قائمة «قبل النشر»، والترجمة.

دفتر المصادر خاص بصاحبه: بيانات المصدر كلها مشفّرة (crypto.py) في data_enc، ولا يراها إلا صاحبها
ومن شاركها معه بالاسم. لا تدخل البحث العام ولا تظهر للمدير.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import JSON, Boolean, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from marsad.db import Base, UTCDateTime, utcnow


class Contact(Base):
    """مصدر بشري. الاسم والصفة والجهة والمجال وطرق التواصل والموثوقية وسببها والملاحظات كلها في data_enc."""

    __tablename__ = "contacts"

    id: Mapped[int] = mapped_column(primary_key=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    data_enc: Mapped[str] = mapped_column(Text, default="")
    last_contacted_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class ContactKey(Base):
    """مفتاح المصدر (عشوائي) مغلّفًا بالمفتاح العام لكل من يحق له قراءته: صاحبه ومن شاركه معه."""

    __tablename__ = "contact_keys"
    __table_args__ = (UniqueConstraint("contact_id", "user_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    contact_id: Mapped[int] = mapped_column(ForeignKey("contacts.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    wrapped: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class ContactShare(Base):
    """مشاركة مصدر مع زميل بعينه (يراه ويسجّل تواصله، ولا يعدّله)."""

    __tablename__ = "contact_shares"
    __table_args__ = (UniqueConstraint("contact_id", "user_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    contact_id: Mapped[int] = mapped_column(ForeignKey("contacts.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    shared_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class ContactLink(Base):
    """ربط المصدر بشخص أو جهة (entity) أو بادّعاء استُشير فيه (claim)."""

    __tablename__ = "contact_links"
    __table_args__ = (UniqueConstraint("contact_id", "kind", "target_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    contact_id: Mapped[int] = mapped_column(ForeignKey("contacts.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(10))  # entity | claim
    target_id: Mapped[int] = mapped_column(Integer, index=True)
    note_enc: Mapped[str] = mapped_column(Text, default="")
    added_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class ContactLog(Base):
    """سجل تواصل: متى، بأي وسيلة، وملاحظة مشفّرة."""

    __tablename__ = "contact_logs"

    id: Mapped[int] = mapped_column(primary_key=True)
    contact_id: Mapped[int] = mapped_column(ForeignKey("contacts.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    method: Mapped[str] = mapped_column(String(20), default="")
    note_enc: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class InfoRequest(Base):
    """طلب حصول على معلومات: الجهة والموضوع وتاريخ التقديم والمهلة القانونية والحالة والرد ومرفقاته."""

    __tablename__ = "info_requests"

    id: Mapped[int] = mapped_column(primary_key=True)
    owner_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    shared: Mapped[bool] = mapped_column(Boolean, default=False)  # يراه كل من يملك صلاحية الطلبات
    authority: Mapped[str] = mapped_column(String(300))
    subject: Mapped[str] = mapped_column(String(500))
    details: Mapped[str] = mapped_column(Text, default="")
    reference: Mapped[str] = mapped_column(String(120), default="")  # رقم الطلب لدى الجهة
    submitted_at: Mapped[datetime] = mapped_column(UTCDateTime, index=True)
    deadline_days: Mapped[int] = mapped_column(Integer, default=30)
    due_at: Mapped[datetime] = mapped_column(UTCDateTime, index=True)
    status: Mapped[str] = mapped_column(String(12), default="submitted", index=True)
    reply_text: Mapped[str] = mapped_column(Text, default="")
    replied_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    attachments: Mapped[list] = mapped_column(JSON, default=list)  # [{path, name, sha256, size, added_at}]
    case_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    reminded_before_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    reminded_late_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    history: Mapped[list] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class PrepublishCheck(Base):
    """قائمة «قبل النشر» لادّعاء (claim) أو مسودة قصة (draft): من علّم أي بند ومتى، والإكمال أو التجاوز بسبب."""

    __tablename__ = "prepublish_checks"
    __table_args__ = (UniqueConstraint("kind", "target_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(10))  # claim | draft
    target_id: Mapped[int] = mapped_column(Integer, index=True)
    state: Mapped[dict] = mapped_column(JSON, default=dict)  # المفتاح ← {done, by, at}
    outcome: Mapped[str] = mapped_column(String(10), default="")  # "" | completed | override
    reason: Mapped[str] = mapped_column(Text, default="")
    decided_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    text_hash: Mapped[str] = mapped_column(String(64), default="")  # بصمة النص لحظة الإكمال
    history: Mapped[list] = mapped_column(JSON, default=list)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class Translation(Base):
    """ترجمة مادة مرصودة (item) أو دليل (evidence) بالمساعد الذكي، محفوظة معها."""

    __tablename__ = "translations"

    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(10))  # item | evidence
    target_id: Mapped[int] = mapped_column(Integer, index=True)
    source_lang: Mapped[str] = mapped_column(String(10), default="")
    target_lang: Mapped[str] = mapped_column(String(10), default="ar")
    original: Mapped[str] = mapped_column(Text, default="")
    translated: Mapped[str] = mapped_column(Text, default="")
    engine: Mapped[str] = mapped_column(String(200), default="")
    batch_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    status: Mapped[str] = mapped_column(String(10), default="pending")  # pending | ready | choose | failed
    error: Mapped[str] = mapped_column(Text, default="")
    truncated: Mapped[bool] = mapped_column(Boolean, default=False)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    chosen_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
