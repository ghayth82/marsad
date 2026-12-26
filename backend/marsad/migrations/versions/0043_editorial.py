"""editorial (Q2، الجولة الرابعة): دمج الشائعات وفكّه، وسجل النشر، وقواعد الجمع التلقائي في «حدث جارٍ»

Revision ID: 0043_editorial
Revises: 0042_privacy_fixes
Create Date: 2026-12-27 09:30:00
"""

import sqlalchemy as sa
from alembic import op

from marsad.db import UTCDateTime

revision = '0043_editorial'
down_revision = '0042_privacy_fixes'
branch_labels = None
depends_on = None


def _user(col: str):
    return sa.ForeignKeyConstraint([col], ['users.id'], ondelete='SET NULL')


def upgrade() -> None:
    op.create_table(
        'claim_merges',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('survivor_id', sa.Integer(), nullable=False),
        sa.Column('merged_id', sa.Integer(), nullable=False),
        sa.Column('moved', sa.JSON(), nullable=False),
        sa.Column('note', sa.Text(), nullable=False),
        sa.Column('by', sa.Integer(), nullable=True),
        sa.Column('at', UTCDateTime(timezone=True), nullable=False),
        sa.Column('undone_at', UTCDateTime(timezone=True), nullable=True),
        sa.Column('undone_by', sa.Integer(), nullable=True),
        sa.ForeignKeyConstraint(['survivor_id'], ['claims.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['merged_id'], ['claims.id'], ondelete='CASCADE'),
        _user('by'), _user('undone_by'),
        sa.PrimaryKeyConstraint('id'),
        if_not_exists=True,
    )
    op.create_index('ix_claim_merges_survivor_id', 'claim_merges', ['survivor_id'], if_not_exists=True)
    op.create_index('ix_claim_merges_merged_id', 'claim_merges', ['merged_id'], if_not_exists=True)
    op.create_index('ix_claim_merges_at', 'claim_merges', ['at'], if_not_exists=True)
    op.create_table(
        'publications',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('claim_id', sa.Integer(), nullable=False),
        sa.Column('verdict_id', sa.Integer(), nullable=True),
        sa.Column('channel', sa.String(length=20), nullable=False),
        sa.Column('url', sa.String(length=1000), nullable=False),
        sa.Column('note', sa.String(length=500), nullable=False),
        sa.Column('at', UTCDateTime(timezone=True), nullable=False),
        sa.Column('by', sa.Integer(), nullable=True),
        sa.Column('created_at', UTCDateTime(timezone=True), nullable=False),
        sa.Column('meta', sa.JSON(), nullable=True),
        sa.ForeignKeyConstraint(['claim_id'], ['claims.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['verdict_id'], ['verdicts.id'], ondelete='SET NULL'),
        _user('by'),
        sa.PrimaryKeyConstraint('id'),
        if_not_exists=True,
    )
    op.create_index('ix_publications_claim_id', 'publications', ['claim_id'], if_not_exists=True)
    op.create_index('ix_publications_verdict_id', 'publications', ['verdict_id'], if_not_exists=True)
    op.create_index('ix_publications_at', 'publications', ['at'], if_not_exists=True)
    cols = {c['name'] for c in sa.inspect(op.get_bind()).get_columns('crisis_events')}
    if 'rules' not in cols:
        with op.batch_alter_table('crisis_events') as b:
            b.add_column(sa.Column('rules', sa.JSON(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('crisis_events') as b:
        b.drop_column('rules')
    op.drop_table('publications')
    op.drop_table('claim_merges')
