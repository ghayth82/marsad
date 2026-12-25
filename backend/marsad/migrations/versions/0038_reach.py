"""reach (K6): الوصول والتفاعل وقدرات تحقق جديدة

Revision ID: 0038_reach
Revises: 0037_newsroom_mgmt
Create Date: 2026-12-25 12:00:00
"""

import sqlalchemy as sa
from alembic import op

from marsad.db import UTCDateTime

revision = '0038_reach'
down_revision = '0037_newsroom_mgmt'
branch_labels = None
depends_on = None


def _user(col: str):
    return sa.ForeignKeyConstraint([col], ['users.id'], ondelete='SET NULL')


def upgrade() -> None:
    op.create_table(
        'reach_counts',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('day', sa.String(length=10), nullable=False),
        sa.Column('scope', sa.String(length=16), nullable=False),
        sa.Column('ref', sa.Integer(), nullable=False),
        sa.Column('metric', sa.String(length=24), nullable=False),
        sa.Column('n', sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('day', 'scope', 'ref', 'metric', name='uq_reach_counts'),
        if_not_exists=True,
    )
    op.create_index('ix_reach_counts_day', 'reach_counts', ['day'], if_not_exists=True)
    op.create_table(
        'prebunks',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('title', sa.String(length=200), nullable=False),
        sa.Column('technique', sa.String(length=24), nullable=False),
        sa.Column('season_id', sa.Integer(), nullable=True),
        sa.Column('text', sa.Text(), nullable=False),
        sa.Column('tip', sa.Text(), nullable=False),
        sa.Column('sources', sa.JSON(), nullable=False),
        sa.Column('status', sa.String(length=10), nullable=False),
        sa.Column('token', sa.String(length=64), nullable=True),
        sa.Column('created_by', sa.Integer(), nullable=True),
        sa.Column('approved_by', sa.Integer(), nullable=True),
        sa.Column('approved_at', UTCDateTime(timezone=True), nullable=True),
        sa.Column('created_at', UTCDateTime(timezone=True), nullable=False),
        sa.Column('updated_at', UTCDateTime(timezone=True), nullable=False),
        _user('created_by'), _user('approved_by'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('token'),
        if_not_exists=True,
    )
    op.create_table(
        'card_codes',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('code', sa.String(length=12), nullable=False),
        sa.Column('claim_id', sa.Integer(), nullable=False),
        sa.Column('verdict_id', sa.Integer(), nullable=True),
        sa.Column('size', sa.String(length=10), nullable=False),
        sa.Column('created_by', sa.Integer(), nullable=True),
        sa.Column('created_at', UTCDateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['claim_id'], ['claims.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['verdict_id'], ['verdicts.id'], ondelete='SET NULL'),
        _user('created_by'),
        sa.PrimaryKeyConstraint('id'),
        if_not_exists=True,
    )
    op.create_index('ix_card_codes_code', 'card_codes', ['code'], unique=True, if_not_exists=True)
    op.create_index('ix_card_codes_claim_id', 'card_codes', ['claim_id'], if_not_exists=True)
    op.create_table(
        'audio_sources',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('title', sa.String(length=200), nullable=False),
        sa.Column('url', sa.String(length=1000), nullable=False),
        sa.Column('kind', sa.String(length=10), nullable=False),
        sa.Column('windows', sa.String(length=100), nullable=False),
        sa.Column('active', sa.Boolean(), nullable=False),
        sa.Column('seen', sa.JSON(), nullable=False),
        sa.Column('last_run', UTCDateTime(timezone=True), nullable=True),
        sa.Column('last_error', sa.String(length=300), nullable=False),
        sa.Column('created_by', sa.Integer(), nullable=True),
        sa.Column('created_at', UTCDateTime(timezone=True), nullable=False),
        _user('created_by'),
        sa.PrimaryKeyConstraint('id'),
        if_not_exists=True,
    )
    op.create_table(
        'osm_features',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('osm_id', sa.String(length=24), nullable=False),
        sa.Column('kind', sa.String(length=24), nullable=False),
        sa.Column('name', sa.String(length=200), nullable=False),
        sa.Column('lat', sa.Float(), nullable=False),
        sa.Column('lon', sa.Float(), nullable=False),
        sa.PrimaryKeyConstraint('id'),
        if_not_exists=True,
    )
    op.create_index('ix_osm_features_kind', 'osm_features', ['kind'], if_not_exists=True)
    op.create_index('ix_osm_features_lat', 'osm_features', ['lat'], if_not_exists=True)
    op.create_table(
        'site_signals',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('outlet_id', sa.Integer(), nullable=False),
        sa.Column('kind', sa.String(length=16), nullable=False),
        sa.Column('value', sa.String(length=200), nullable=False),
        sa.Column('seen_at', UTCDateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['outlet_id'], ['outlets.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('outlet_id', 'kind', 'value', name='uq_site_signals'),
        if_not_exists=True,
    )
    op.create_index('ix_site_signals_outlet_id', 'site_signals', ['outlet_id'], if_not_exists=True)
    op.create_index('ix_site_signals_value', 'site_signals', ['value'], if_not_exists=True)


def downgrade() -> None:
    for t in ('site_signals', 'osm_features', 'audio_sources', 'card_codes', 'prebunks', 'reach_counts'):
        op.drop_table(t)
