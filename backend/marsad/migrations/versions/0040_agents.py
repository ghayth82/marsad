"""agents: ما يُسمح للمساعد الذكي، ووكلاء التحقق، وخطط التحقق (26 ديسمبر، أفكار من opencode)

Revision ID: 0040_agents
Revises: 0039_engine_catalog
Create Date: 2026-12-26 18:00:00
"""

import sqlalchemy as sa
from alembic import op

from marsad.db import UTCDateTime

revision = '0040_agents'
down_revision = '0039_engine_catalog'
branch_labels = None
depends_on = None


def _user(col: str, ondelete: str = 'SET NULL'):
    return sa.ForeignKeyConstraint([col], ['users.id'], ondelete=ondelete)


def upgrade() -> None:
    op.create_table(
        'assistant_grants',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('action', sa.String(length=32), nullable=False),
        sa.Column('resource', sa.String(length=300), nullable=False),
        sa.Column('kind', sa.String(length=8), nullable=False),
        sa.Column('context', sa.JSON(), nullable=False),
        sa.Column('created_at', UTCDateTime(timezone=True), nullable=False),
        sa.Column('expires_at', UTCDateTime(timezone=True), nullable=True),
        sa.Column('used_at', UTCDateTime(timezone=True), nullable=True),
        _user('user_id', 'CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        if_not_exists=True,
    )
    op.create_index('ix_assistant_grants_user_id', 'assistant_grants', ['user_id'], if_not_exists=True)
    op.create_table(
        'verification_agents',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('name', sa.String(length=80), nullable=False),
        sa.Column('description', sa.String(length=400), nullable=False),
        sa.Column('engine', sa.String(length=120), nullable=False),
        sa.Column('mode', sa.String(length=8), nullable=False),
        sa.Column('steps', sa.Integer(), nullable=False),
        sa.Column('tools', sa.JSON(), nullable=False),
        sa.Column('rules', sa.JSON(), nullable=False),
        sa.Column('instructions', sa.Text(), nullable=False),
        sa.Column('source', sa.Text(), nullable=False),
        sa.Column('enabled', sa.Boolean(), nullable=False),
        sa.Column('builtin', sa.Boolean(), nullable=False),
        sa.Column('created_by', sa.Integer(), nullable=True),
        sa.Column('created_at', UTCDateTime(timezone=True), nullable=False),
        sa.Column('updated_at', UTCDateTime(timezone=True), nullable=False),
        _user('created_by'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('name'),
        if_not_exists=True,
    )
    op.create_table(
        'verification_plans',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('claim_id', sa.Integer(), nullable=False),
        sa.Column('agent_id', sa.Integer(), nullable=True),
        sa.Column('agent_name', sa.String(length=80), nullable=False),
        sa.Column('batch_id', sa.Integer(), nullable=True),
        sa.Column('status', sa.String(length=10), nullable=False),
        sa.Column('source', sa.String(length=160), nullable=False),
        sa.Column('steps', sa.JSON(), nullable=False),
        sa.Column('max_steps', sa.Integer(), nullable=False),
        sa.Column('created_by', sa.Integer(), nullable=True),
        sa.Column('created_at', UTCDateTime(timezone=True), nullable=False),
        sa.Column('chosen_by', sa.Integer(), nullable=True),
        sa.Column('chosen_at', UTCDateTime(timezone=True), nullable=True),
        sa.Column('updated_at', UTCDateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['claim_id'], ['claims.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['agent_id'], ['verification_agents.id'], ondelete='SET NULL'),
        _user('created_by'), _user('chosen_by'),
        sa.PrimaryKeyConstraint('id'),
        if_not_exists=True,
    )
    op.create_index('ix_verification_plans_claim_id', 'verification_plans', ['claim_id'], if_not_exists=True)


def downgrade() -> None:
    op.drop_table('verification_plans')
    op.drop_table('verification_agents')
    op.drop_table('assistant_grants')
