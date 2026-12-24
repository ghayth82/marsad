"""performance (H5): فهارس ناقصة وجدول الحساب المسبق للإحصاءات

Revision ID: 0026_performance
Revises: 0025_edu_observatory
Create Date: 2026-12-24 12:00:00

- فهارس: notifications.user_id (تنبيهات كل مستخدم)، claims.status (القوائم حسب الحالة)، والمفتاحان الأجنبيان
  claims.first_item_id وclaims.official_item_id (PostgreSQL لا يفهرس المفاتيح الأجنبية، فحذف خبر كان يمسح جدول
  الادّعاءات كله لتطبيق ON DELETE SET NULL).
- item_facets: ما يُستخرج من نص الخبر مرة واحدة للإحصاءات (المحافظات)، يملؤه العامل كل خمس دقائق.
"""

import sqlalchemy as sa
from alembic import op

from marsad.db import UTCDateTime

revision = '0026_performance'
down_revision = '0025_edu_observatory'
branch_labels = None
depends_on = None

INDEXES = [
    ("ix_notifications_user_id", "notifications", ["user_id"]),
    ("ix_claims_status", "claims", ["status"]),
    ("ix_claims_first_item_id", "claims", ["first_item_id"]),
    ("ix_claims_official_item_id", "claims", ["official_item_id"]),
]


def upgrade() -> None:
    for name, table, cols in INDEXES:
        op.create_index(name, table, cols, unique=False, if_not_exists=True)
    op.create_table(
        'item_facets',
        sa.Column('item_id', sa.Integer(), nullable=False),
        sa.Column('sig', sa.String(length=80), nullable=False),
        sa.Column('govs', sa.String(length=300), nullable=False),
        sa.Column('computed_at', UTCDateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['item_id'], ['items.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('item_id'),
        if_not_exists=True,
    )


def downgrade() -> None:
    op.drop_table('item_facets', if_exists=True)
    for name, table, _ in INDEXES:
        op.drop_index(name, table_name=table, if_exists=True)
