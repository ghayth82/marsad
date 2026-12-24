"""privacy and public outputs (J1): أرقام مرسلي واتساب ومن يراها، طابور الرد على المبلّغ، مواد المختبر السرية، حصص رموز الشركاء

Revision ID: 0028_privacy
Revises: 0027_new_capabilities
Create Date: 2026-12-24 20:00:00
"""

import sqlalchemy as sa
from alembic import op

from marsad.db import UTCDateTime

revision = '0028_privacy'
down_revision = '0027_new_capabilities'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'claim_senders',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('claim_id', sa.Integer(), nullable=False),
        sa.Column('position', sa.Integer(), nullable=False, server_default='1'),
        sa.Column('sender_hash', sa.String(length=64), nullable=False, server_default=''),
        sa.Column('sender_enc', sa.Text(), nullable=True),
        sa.Column('created_at', UTCDateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['claim_id'], ['claims.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_claim_senders_claim_id', 'claim_senders', ['claim_id'])
    op.create_index('ix_claim_senders_sender_hash', 'claim_senders', ['sender_hash'])
    op.create_index('ix_claim_senders_created_at', 'claim_senders', ['created_at'])
    op.create_table(
        'sender_view_grants',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('subject', sa.String(length=8), nullable=False),
        sa.Column('subject_id', sa.Integer(), nullable=False),
        sa.Column('expires_at', UTCDateTime(timezone=True), nullable=True),
        sa.Column('granted_by', sa.Integer(), nullable=True),
        sa.Column('created_at', UTCDateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['granted_by'], ['users.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id'),
    )
    with op.batch_alter_table('tips') as b:
        b.add_column(sa.Column('reply_state', sa.JSON(), nullable=True))
    with op.batch_alter_table('media_files') as b:
        b.add_column(sa.Column('case_id', sa.Integer(), nullable=True))
        b.create_index('ix_media_files_case_id', ['case_id'])
    with op.batch_alter_table('api_tokens') as b:
        b.add_column(sa.Column('daily_limit', sa.Integer(), nullable=False, server_default='200'))
        b.add_column(sa.Column('quota', sa.JSON(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('api_tokens') as b:
        b.drop_column('quota')
        b.drop_column('daily_limit')
    with op.batch_alter_table('media_files') as b:
        b.drop_index('ix_media_files_case_id')
        b.drop_column('case_id')
    with op.batch_alter_table('tips') as b:
        b.drop_column('reply_state')
    op.drop_table('sender_view_grants', if_exists=True)
    op.drop_table('claim_senders', if_exists=True)
