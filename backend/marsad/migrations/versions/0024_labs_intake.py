"""labs & intake (H2b): جدول الأختام الزمنية الموثوقة (RFC 3161) لنسخ الصفحات وملفات المختبر

Revision ID: 0024_labs_intake
Revises: 0023_claims_standards
Create Date: 2026-12-24 10:00:00
"""

from alembic import op
import sqlalchemy as sa

revision = '0024_labs_intake'
down_revision = '0023_claims_standards'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "trusted_stamps",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("kind", sa.String(length=12), nullable=False),
        sa.Column("ref_id", sa.Integer(), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("tsa_url", sa.String(length=500), nullable=False, server_default=""),
        sa.Column("token_path", sa.String(length=500), nullable=False, server_default=""),
        sa.Column("gen_time", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_trusted_stamps_ref_id", "trusted_stamps", ["ref_id"])
    op.create_index("ix_trusted_stamps_sha256", "trusted_stamps", ["sha256"])


def downgrade() -> None:
    op.drop_index("ix_trusted_stamps_sha256", table_name="trusted_stamps")
    op.drop_index("ix_trusted_stamps_ref_id", table_name="trusted_stamps")
    op.drop_table("trusted_stamps")
