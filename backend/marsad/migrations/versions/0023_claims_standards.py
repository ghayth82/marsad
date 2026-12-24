"""claims standards (H2a): رابط المقال المنشور والتصنيف الفرعي وبيانات إضافية للحكم (ClaimReview، التصحيحات، المساءلة)

Revision ID: 0023_claims_standards
Revises: 0022_security
Create Date: 2026-12-24 11:00:00
"""

import sqlalchemy as sa
from alembic import op


revision = '0023_claims_standards'
down_revision = '0022_security'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('verdicts', schema=None) as batch_op:
        batch_op.add_column(sa.Column('sublabel', sa.String(length=30), nullable=False, server_default=''))
        batch_op.add_column(sa.Column('published_url', sa.String(length=1000), nullable=False, server_default=''))
        batch_op.add_column(sa.Column('meta', sa.JSON(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('verdicts', schema=None) as batch_op:
        batch_op.drop_column('meta')
        batch_op.drop_column('published_url')
        batch_op.drop_column('sublabel')
