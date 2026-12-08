"""campaigns: coordinated-campaign clusters (personal share tokens reuse api_tokens with scope share.send)

Revision ID: 0014_campaigns_share
Revises: 0013_visual_tools
Create Date: 2026-12-08 12:00:00
"""

import sqlalchemy as sa
from alembic import op

import marsad.db


revision = '0014_campaigns_share'
down_revision = '0013_visual_tools'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('campaigns',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('first_item_id', sa.Integer(), nullable=True),
    sa.Column('text', sa.Text(), nullable=False),
    sa.Column('item_ids', sa.JSON(), nullable=False),
    sa.Column('items', sa.JSON(), nullable=False),
    sa.Column('accounts', sa.JSON(), nullable=False),
    sa.Column('first_account', sa.String(length=300), nullable=False),
    sa.Column('first_at', marsad.db.UTCDateTime(timezone=True), nullable=True),
    sa.Column('last_at', marsad.db.UTCDateTime(timezone=True), nullable=True),
    sa.Column('size', sa.Integer(), nullable=False),
    sa.Column('similarity', sa.Float(), nullable=False),
    sa.Column('status', sa.String(length=12), nullable=False),
    sa.Column('note', sa.Text(), nullable=False),
    sa.Column('claim_id', sa.Integer(), nullable=True),
    sa.Column('reviewed_by', sa.Integer(), nullable=True),
    sa.Column('params', sa.JSON(), nullable=False),
    sa.Column('detected_at', marsad.db.UTCDateTime(timezone=True), nullable=False),
    sa.Column('updated_at', marsad.db.UTCDateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['claim_id'], ['claims.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['reviewed_by'], ['users.id'], ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('campaigns', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_campaigns_first_item_id'), ['first_item_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_campaigns_first_at'), ['first_at'], unique=False)
        batch_op.create_index(batch_op.f('ix_campaigns_status'), ['status'], unique=False)
        batch_op.create_index(batch_op.f('ix_campaigns_detected_at'), ['detected_at'], unique=False)


def downgrade() -> None:
    with op.batch_alter_table('campaigns', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_campaigns_detected_at'))
        batch_op.drop_index(batch_op.f('ix_campaigns_status'))
        batch_op.drop_index(batch_op.f('ix_campaigns_first_at'))
        batch_op.drop_index(batch_op.f('ix_campaigns_first_item_id'))
    op.drop_table('campaigns')
