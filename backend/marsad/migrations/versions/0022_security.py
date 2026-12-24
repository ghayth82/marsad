"""security (H1): تشفير دفتر المصادر لكل مستخدم، جلسات الأجهزة، سجل الأمان

Revision ID: 0022_security
Revises: 0021_journalist_training
Create Date: 2026-12-24 10:00:00
"""

from alembic import op  # noqa: F401
import sqlalchemy as sa  # noqa: F401

revision = '0022_security'
down_revision = '0021_journalist_training'
branch_labels = None
depends_on = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
