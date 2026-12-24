"""editorial (J2): ملاحظات داخلية على الشائعة، وسجل الاعتراضات على الأحكام

Revision ID: 0029_editorial
Revises: 0028_privacy
Create Date: 2026-12-24 20:00:00
"""

import sqlalchemy as sa
from alembic import op

from marsad.db import UTCDateTime

revision = '0029_editorial'
down_revision = '0028_privacy'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "claim_notes",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("claim_id", sa.Integer(), sa.ForeignKey("claims.id", ondelete="CASCADE"), nullable=False),
        sa.Column("author_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("mentions", sa.JSON(), nullable=False),
        sa.Column("created_at", UTCDateTime(), nullable=False),
    )
    op.create_index("ix_claim_notes_claim_id", "claim_notes", ["claim_id"])
    op.create_index("ix_claim_notes_created_at", "claim_notes", ["created_at"])
    op.create_table(
        "claim_appeals",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("claim_id", sa.Integer(), sa.ForeignKey("claims.id", ondelete="CASCADE"), nullable=False),
        sa.Column("complainant", sa.String(300), nullable=False),
        sa.Column("contact", sa.String(300), nullable=False),
        sa.Column("channel", sa.String(40), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("received_at", UTCDateTime(), nullable=False),
        sa.Column("due_at", UTCDateTime(), nullable=True),
        sa.Column("status", sa.String(12), nullable=False),
        sa.Column("outcome", sa.Text(), nullable=False),
        sa.Column("legal", sa.Boolean(), nullable=False),
        sa.Column("decided_by", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("decided_at", UTCDateTime(), nullable=True),
        sa.Column("created_by", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", UTCDateTime(), nullable=False),
    )
    for col in ("claim_id", "received_at", "due_at", "status"):
        op.create_index(f"ix_claim_appeals_{col}", "claim_appeals", [col])


def downgrade() -> None:
    op.drop_table("claim_appeals")
    op.drop_table("claim_notes")
