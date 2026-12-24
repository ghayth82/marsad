"""desk features (J5): مكتب الانتخابات، المخاطر القانونية، الحدث الجاري، صفحة «كيف تحققنا» العامة

Revision ID: 0032_desk_features
Revises: 0031_onboarding
Create Date: 2026-12-24 21:00:00
"""

import sqlalchemy as sa
from alembic import op

from marsad.db import UTCDateTime

revision = '0032_desk_features'
down_revision = '0031_onboarding'
branch_labels = None
depends_on = None


def _user_fk(col: str):
    return sa.ForeignKeyConstraint([col], ['users.id'], ondelete='SET NULL')


def upgrade() -> None:
    op.create_table(
        'speaker_profiles',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('entity_id', sa.Integer(), nullable=False),
        sa.Column('role', sa.String(length=40), nullable=False),
        sa.Column('district', sa.String(length=200), nullable=False),
        sa.Column('list_name', sa.String(length=200), nullable=False),
        sa.Column('note', sa.Text(), nullable=False),
        sa.Column('updated_at', UTCDateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['entity_id'], ['entities.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        if_not_exists=True,
    )
    op.create_index('ix_speaker_profiles_entity_id', 'speaker_profiles', ['entity_id'], unique=True, if_not_exists=True)
    op.create_table(
        'speaker_links',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('claim_id', sa.Integer(), nullable=False),
        sa.Column('entity_id', sa.Integer(), nullable=False),
        sa.Column('created_by', sa.Integer(), nullable=True),
        sa.Column('created_at', UTCDateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['claim_id'], ['claims.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['entity_id'], ['entities.id'], ondelete='CASCADE'),
        _user_fk('created_by'),
        sa.PrimaryKeyConstraint('id'),
        if_not_exists=True,
    )
    op.create_index('ix_speaker_links_claim_id', 'speaker_links', ['claim_id'], unique=True, if_not_exists=True)
    op.create_index('ix_speaker_links_entity_id', 'speaker_links', ['entity_id'], if_not_exists=True)
    op.create_table(
        'legal_risks',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('claim_id', sa.Integer(), nullable=True),
        sa.Column('case_id', sa.Integer(), nullable=True),
        sa.Column('kind', sa.String(length=16), nullable=False),
        sa.Column('title', sa.String(length=300), nullable=False),
        sa.Column('details', sa.Text(), nullable=False),
        sa.Column('received_at', UTCDateTime(timezone=True), nullable=True),
        sa.Column('file_path', sa.String(length=500), nullable=False),
        sa.Column('file_name', sa.String(length=300), nullable=False),
        sa.Column('sha256', sa.String(length=64), nullable=False),
        sa.Column('review', sa.String(length=12), nullable=False),
        sa.Column('review_note', sa.Text(), nullable=False),
        sa.Column('hold', sa.Boolean(), nullable=False),
        sa.Column('status', sa.String(length=10), nullable=False),
        sa.Column('created_by', sa.Integer(), nullable=True),
        sa.Column('created_at', UTCDateTime(timezone=True), nullable=False),
        sa.Column('closed_at', UTCDateTime(timezone=True), nullable=True),
        sa.Column('closed_by', sa.Integer(), nullable=True),
        sa.ForeignKeyConstraint(['claim_id'], ['claims.id'], ondelete='CASCADE'),
        _user_fk('created_by'),
        _user_fk('closed_by'),
        sa.PrimaryKeyConstraint('id'),
        if_not_exists=True,
    )
    op.create_index('ix_legal_risks_claim_id', 'legal_risks', ['claim_id'], if_not_exists=True)
    op.create_index('ix_legal_risks_case_id', 'legal_risks', ['case_id'], if_not_exists=True)
    op.create_index('ix_legal_risks_status', 'legal_risks', ['status'], if_not_exists=True)
    op.create_table(
        'crisis_events',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('title', sa.String(length=300), nullable=False),
        sa.Column('kind', sa.String(length=20), nullable=False),
        sa.Column('status', sa.String(length=10), nullable=False),
        sa.Column('known', sa.Text(), nullable=False),
        sa.Column('unknown', sa.Text(), nullable=False),
        sa.Column('public_token', sa.String(length=64), nullable=True),
        sa.Column('created_by', sa.Integer(), nullable=True),
        sa.Column('created_at', UTCDateTime(timezone=True), nullable=False),
        sa.Column('updated_at', UTCDateTime(timezone=True), nullable=False),
        sa.Column('closed_at', UTCDateTime(timezone=True), nullable=True),
        _user_fk('created_by'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('public_token'),
        if_not_exists=True,
    )
    op.create_index('ix_crisis_events_status', 'crisis_events', ['status'], if_not_exists=True)
    op.create_table(
        'crisis_links',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('event_id', sa.Integer(), nullable=False),
        sa.Column('kind', sa.String(length=10), nullable=False),
        sa.Column('ref_id', sa.Integer(), nullable=False),
        sa.Column('note', sa.String(length=500), nullable=False),
        sa.Column('added_by', sa.Integer(), nullable=True),
        sa.Column('added_at', UTCDateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['event_id'], ['crisis_events.id'], ondelete='CASCADE'),
        _user_fk('added_by'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('event_id', 'kind', 'ref_id'),
        if_not_exists=True,
    )
    op.create_index('ix_crisis_links_event_id', 'crisis_links', ['event_id'], if_not_exists=True)
    op.create_table(
        'crisis_entries',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('event_id', sa.Integer(), nullable=False),
        sa.Column('text', sa.Text(), nullable=False),
        sa.Column('status', sa.String(length=10), nullable=False),
        sa.Column('author_id', sa.Integer(), nullable=True),
        sa.Column('approved_by', sa.Integer(), nullable=True),
        sa.Column('approved_at', UTCDateTime(timezone=True), nullable=True),
        sa.Column('created_at', UTCDateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['event_id'], ['crisis_events.id'], ondelete='CASCADE'),
        _user_fk('author_id'),
        _user_fk('approved_by'),
        sa.PrimaryKeyConstraint('id'),
        if_not_exists=True,
    )
    op.create_index('ix_crisis_entries_event_id', 'crisis_entries', ['event_id'], if_not_exists=True)
    op.create_table(
        'verdict_pages',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('claim_id', sa.Integer(), nullable=False),
        sa.Column('verdict_id', sa.Integer(), nullable=True),
        sa.Column('token', sa.String(length=64), nullable=False),
        sa.Column('status', sa.String(length=10), nullable=False),
        sa.Column('views', sa.Integer(), nullable=False),
        sa.Column('created_by', sa.Integer(), nullable=True),
        sa.Column('created_at', UTCDateTime(timezone=True), nullable=False),
        sa.Column('revoked_at', UTCDateTime(timezone=True), nullable=True),
        sa.Column('revoked_by', sa.Integer(), nullable=True),
        sa.ForeignKeyConstraint(['claim_id'], ['claims.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['verdict_id'], ['verdicts.id'], ondelete='SET NULL'),
        _user_fk('created_by'),
        _user_fk('revoked_by'),
        sa.PrimaryKeyConstraint('id'),
        if_not_exists=True,
    )
    op.create_index('ix_verdict_pages_claim_id', 'verdict_pages', ['claim_id'], if_not_exists=True)
    op.create_index('ix_verdict_pages_token', 'verdict_pages', ['token'], unique=True, if_not_exists=True)


def downgrade() -> None:
    for t in ('verdict_pages', 'crisis_entries', 'crisis_links', 'crisis_events', 'legal_risks', 'speaker_links', 'speaker_profiles'):
        op.drop_table(t, if_exists=True)
