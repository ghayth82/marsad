"""security review: نطاق طلبات المحركات (صاحب الطلب، قضية الدليل، طلب خاص) — الفريق ف4

Revision ID: 0018_security_review
Revises: 0017_public_observatory
Create Date: 2026-12-08 18:00:00
"""

import sqlalchemy as sa
from alembic import op


revision = '0018_security_review'
down_revision = '0017_public_observatory'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('engine_batches', schema=None) as batch_op:
        batch_op.add_column(sa.Column('case_id', sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column('private', sa.Boolean(), nullable=False, server_default=sa.false()))
        batch_op.create_index(batch_op.f('ix_engine_batches_case_id'), ['case_id'], unique=False)
    # طلبات الترجمة السابقة كانت تُعرض لكل مستخدمي المحركات: تصبح خاصة بصاحبها.
    op.execute("UPDATE engine_batches SET private = " + ("true" if op.get_bind().dialect.name == "postgresql" else "1")
               + " WHERE task = 'translate'")
    op.execute("UPDATE engine_batches SET case_id = (SELECT e.case_id FROM translations t JOIN evidence e ON e.id = t.target_id"
               " WHERE t.batch_id = engine_batches.id AND t.kind = 'evidence' LIMIT 1) WHERE task = 'translate'")


def downgrade() -> None:
    with op.batch_alter_table('engine_batches', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_engine_batches_case_id'))
        batch_op.drop_column('private')
        batch_op.drop_column('case_id')
