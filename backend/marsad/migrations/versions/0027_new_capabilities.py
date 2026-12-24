"""new capabilities (H6): المطابقة بالمعنى، حماية البيانات الشخصية، الجلسة المباشرة، أرشيف الشركاء، مطابقة البلاغات

Revision ID: 0027_new_capabilities
Revises: 0026_performance
Create Date: 2026-12-24 15:00:00
"""

import sqlalchemy as sa
from alembic import op

from marsad.db import UTCDateTime

revision = '0027_new_capabilities'
down_revision = '0026_performance'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'text_vectors',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('kind', sa.String(length=12), nullable=False),
        sa.Column('ref_id', sa.Integer(), nullable=False),
        sa.Column('model', sa.String(length=80), nullable=False),
        sa.Column('dim', sa.Integer(), nullable=False),
        sa.Column('vec', sa.LargeBinary(), nullable=False),
        sa.Column('text_sha', sa.String(length=64), nullable=False),
        sa.Column('created_at', UTCDateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('kind', 'ref_id', 'model'),
        if_not_exists=True,
    )
    op.create_index('ix_text_vectors_kind', 'text_vectors', ['kind'], if_not_exists=True)
    op.create_index('ix_text_vectors_ref_id', 'text_vectors', ['ref_id'], if_not_exists=True)
    op.create_table(
        'dsr_requests',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('code', sa.String(length=12), nullable=False),
        sa.Column('kind', sa.String(length=16), nullable=False),
        sa.Column('subject_name', sa.String(length=300), nullable=False),
        sa.Column('subject_contact', sa.String(length=300), nullable=False),
        sa.Column('identifiers', sa.JSON(), nullable=False),
        sa.Column('details', sa.Text(), nullable=False),
        sa.Column('received_at', UTCDateTime(timezone=True), nullable=False),
        sa.Column('due_at', UTCDateTime(timezone=True), nullable=False),
        sa.Column('status', sa.String(length=12), nullable=False),
        sa.Column('log', sa.JSON(), nullable=False),
        sa.Column('created_by', sa.Integer(), nullable=True),
        sa.Column('closed_at', UTCDateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(['created_by'], ['users.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id'),
        if_not_exists=True,
    )
    op.create_index('ix_dsr_requests_code', 'dsr_requests', ['code'], unique=True, if_not_exists=True)
    op.create_index('ix_dsr_requests_due_at', 'dsr_requests', ['due_at'], if_not_exists=True)
    op.create_index('ix_dsr_requests_status', 'dsr_requests', ['status'], if_not_exists=True)
    op.create_table(
        'breach_incidents',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('title', sa.String(length=300), nullable=False),
        sa.Column('description', sa.Text(), nullable=False),
        sa.Column('discovered_at', UTCDateTime(timezone=True), nullable=False),
        sa.Column('status', sa.String(length=12), nullable=False),
        sa.Column('checklist', sa.JSON(), nullable=False),
        sa.Column('authority_notified_at', UTCDateTime(timezone=True), nullable=True),
        sa.Column('subjects_notified_at', UTCDateTime(timezone=True), nullable=True),
        sa.Column('notes', sa.Text(), nullable=False),
        sa.Column('created_by', sa.Integer(), nullable=True),
        sa.Column('created_at', UTCDateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['created_by'], ['users.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id'),
        if_not_exists=True,
    )
    op.create_table(
        'live_sessions',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('title', sa.String(length=300), nullable=False),
        sa.Column('source', sa.String(length=10), nullable=False),
        sa.Column('url', sa.String(length=1000), nullable=False),
        sa.Column('status', sa.String(length=10), nullable=False),
        sa.Column('meta', sa.JSON(), nullable=False),
        sa.Column('created_by', sa.Integer(), nullable=True),
        sa.Column('created_at', UTCDateTime(timezone=True), nullable=False),
        sa.Column('ended_at', UTCDateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(['created_by'], ['users.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id'),
        if_not_exists=True,
    )
    op.create_index('ix_live_sessions_created_at', 'live_sessions', ['created_at'], if_not_exists=True)
    op.create_table(
        'live_segments',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('session_id', sa.Integer(), nullable=False),
        sa.Column('seq', sa.Integer(), nullable=False),
        sa.Column('start', sa.Float(), nullable=False),
        sa.Column('end', sa.Float(), nullable=False),
        sa.Column('text', sa.Text(), nullable=False),
        sa.Column('reasons', sa.JSON(), nullable=False),
        sa.Column('score', sa.Float(), nullable=False),
        sa.Column('claim_id', sa.Integer(), nullable=True),
        sa.Column('created_at', UTCDateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['session_id'], ['live_sessions.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['claim_id'], ['claims.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id'),
        if_not_exists=True,
    )
    op.create_index('ix_live_segments_session_id', 'live_segments', ['session_id'], if_not_exists=True)
    op.create_table(
        'partner_feeds',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('name', sa.String(length=200), nullable=False),
        sa.Column('url', sa.String(length=1000), nullable=False),
        sa.Column('token_enc', sa.Text(), nullable=True),
        sa.Column('enabled', sa.Boolean(), nullable=False),
        sa.Column('last_fetched_at', UTCDateTime(timezone=True), nullable=True),
        sa.Column('last_status', sa.String(length=300), nullable=False),
        sa.Column('count', sa.Integer(), nullable=False),
        sa.Column('created_by', sa.Integer(), nullable=True),
        sa.Column('created_at', UTCDateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['created_by'], ['users.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id'),
        if_not_exists=True,
    )
    op.create_table(
        'partner_verdicts',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('feed_id', sa.Integer(), nullable=False),
        sa.Column('ext_id', sa.String(length=300), nullable=False),
        sa.Column('claim_text', sa.Text(), nullable=False),
        sa.Column('norm', sa.Text(), nullable=False),
        sa.Column('label', sa.String(length=40), nullable=False),
        sa.Column('url', sa.String(length=1000), nullable=False),
        sa.Column('reviewed_at', sa.String(length=40), nullable=False),
        sa.Column('partner', sa.String(length=200), nullable=False),
        sa.Column('data', sa.JSON(), nullable=False),
        sa.Column('imported_at', UTCDateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['feed_id'], ['partner_feeds.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('feed_id', 'ext_id'),
        if_not_exists=True,
    )
    op.create_index('ix_partner_verdicts_feed_id', 'partner_verdicts', ['feed_id'], if_not_exists=True)
    with op.batch_alter_table('tips') as batch_op:
        batch_op.add_column(sa.Column('matches', sa.JSON(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('tips') as batch_op:
        batch_op.drop_column('matches')
    for t in ('partner_verdicts', 'partner_feeds', 'live_segments', 'live_sessions', 'breach_incidents', 'dsr_requests', 'text_vectors'):
        op.drop_table(t, if_exists=True)
