"""abuse resistance (K2): سجل العمليات المتسلسل، حصة الرموز الذرية وعناوينها المسموحة، وطلبات الموافقة الثانية،
ومجموعة البلاغات المتشابهة (إغراق محتمل)

Revision ID: 0034_abuse
Revises: 0033_public_safety
Create Date: 2026-12-25 13:00:00
"""

import sqlalchemy as sa
from alembic import op

from marsad.db import UTCDateTime

revision = '0034_abuse'
down_revision = '0033_public_safety'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('audit_log') as b:
        b.add_column(sa.Column('chain_hash', sa.String(length=64), server_default='', nullable=False))
    with op.batch_alter_table('api_tokens') as b:
        b.add_column(sa.Column('quota_day', sa.String(length=10), server_default='', nullable=False))
        b.add_column(sa.Column('quota_n', sa.Integer(), server_default='0', nullable=False))
        b.add_column(sa.Column('allow_ips', sa.JSON(), nullable=True))
    with op.batch_alter_table('tips') as b:
        b.add_column(sa.Column('group_id', sa.Integer(), nullable=True))
        b.create_index('ix_tips_group_id', ['group_id'])
    op.create_table(
        'approval_requests',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('action', sa.String(length=60), nullable=False),
        sa.Column('summary', sa.String(length=400), nullable=False),
        sa.Column('payload', sa.JSON(), nullable=False),
        sa.Column('reason', sa.Text(), nullable=False),
        sa.Column('status', sa.String(length=12), nullable=False),
        sa.Column('requested_by', sa.Integer(), nullable=True),
        sa.Column('decided_by', sa.Integer(), nullable=True),
        sa.Column('decided_at', UTCDateTime(), nullable=True),
        sa.Column('created_at', UTCDateTime(), nullable=False),
        sa.ForeignKeyConstraint(['requested_by'], ['users.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['decided_by'], ['users.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_approval_requests_status', 'approval_requests', ['status'])


def downgrade() -> None:
    op.drop_index('ix_approval_requests_status', table_name='approval_requests')
    op.drop_table('approval_requests')
    with op.batch_alter_table('tips') as b:
        b.drop_index('ix_tips_group_id')
        b.drop_column('group_id')
    with op.batch_alter_table('api_tokens') as b:
        b.drop_column('allow_ips')
        b.drop_column('quota_n')
        b.drop_column('quota_day')
    with op.batch_alter_table('audit_log') as b:
        b.drop_column('chain_hash')
