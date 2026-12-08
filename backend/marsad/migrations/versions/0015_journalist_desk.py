"""journalist desk: human sources book, information requests, pre-publish checklist, translations

Revision ID: 0015_journalist_desk
Revises: 0014_campaigns_share
Create Date: 2026-12-08 12:00:00

دفتر المصادر البشرية (مشفّر وخاص)، طلبات الحصول على المعلومات، قائمة «قبل النشر»، والترجمات المحفوظة.
"""

import sqlalchemy as sa
from alembic import op

import marsad.db

revision = '0015_journalist_desk'
down_revision = '0014_campaigns_share'
branch_labels = None
depends_on = None

T = marsad.db.UTCDateTime(timezone=True)


def upgrade() -> None:
    op.create_table('contacts',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('owner_id', sa.Integer(), nullable=False),
    sa.Column('data_enc', sa.Text(), nullable=False),
    sa.Column('last_contacted_at', T, nullable=True),
    sa.Column('created_at', T, nullable=False),
    sa.Column('updated_at', T, nullable=False),
    sa.ForeignKeyConstraint(['owner_id'], ['users.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('contacts', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_contacts_owner_id'), ['owner_id'], unique=False)

    op.create_table('contact_shares',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('contact_id', sa.Integer(), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=False),
    sa.Column('shared_by', sa.Integer(), nullable=True),
    sa.Column('created_at', T, nullable=False),
    sa.ForeignKeyConstraint(['contact_id'], ['contacts.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['shared_by'], ['users.id'], ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('contact_id', 'user_id')
    )
    with op.batch_alter_table('contact_shares', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_contact_shares_contact_id'), ['contact_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_contact_shares_user_id'), ['user_id'], unique=False)

    op.create_table('contact_links',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('contact_id', sa.Integer(), nullable=False),
    sa.Column('kind', sa.String(length=10), nullable=False),
    sa.Column('target_id', sa.Integer(), nullable=False),
    sa.Column('note_enc', sa.Text(), nullable=False),
    sa.Column('added_by', sa.Integer(), nullable=True),
    sa.Column('created_at', T, nullable=False),
    sa.ForeignKeyConstraint(['contact_id'], ['contacts.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['added_by'], ['users.id'], ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('contact_id', 'kind', 'target_id')
    )
    with op.batch_alter_table('contact_links', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_contact_links_contact_id'), ['contact_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_contact_links_target_id'), ['target_id'], unique=False)

    op.create_table('contact_logs',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('contact_id', sa.Integer(), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=True),
    sa.Column('at', T, nullable=False),
    sa.Column('method', sa.String(length=20), nullable=False),
    sa.Column('note_enc', sa.Text(), nullable=False),
    sa.Column('created_at', T, nullable=False),
    sa.ForeignKeyConstraint(['contact_id'], ['contacts.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('contact_logs', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_contact_logs_contact_id'), ['contact_id'], unique=False)

    op.create_table('info_requests',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('owner_id', sa.Integer(), nullable=True),
    sa.Column('shared', sa.Boolean(), nullable=False),
    sa.Column('authority', sa.String(length=300), nullable=False),
    sa.Column('subject', sa.String(length=500), nullable=False),
    sa.Column('details', sa.Text(), nullable=False),
    sa.Column('reference', sa.String(length=120), nullable=False),
    sa.Column('submitted_at', T, nullable=False),
    sa.Column('deadline_days', sa.Integer(), nullable=False),
    sa.Column('due_at', T, nullable=False),
    sa.Column('status', sa.String(length=12), nullable=False),
    sa.Column('reply_text', sa.Text(), nullable=False),
    sa.Column('replied_at', T, nullable=True),
    sa.Column('attachments', sa.JSON(), nullable=False),
    sa.Column('case_id', sa.Integer(), nullable=True),
    sa.Column('reminded_before_at', T, nullable=True),
    sa.Column('reminded_late_at', T, nullable=True),
    sa.Column('history', sa.JSON(), nullable=False),
    sa.Column('created_at', T, nullable=False),
    sa.Column('updated_at', T, nullable=False),
    sa.ForeignKeyConstraint(['owner_id'], ['users.id'], ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('info_requests', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_info_requests_owner_id'), ['owner_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_info_requests_submitted_at'), ['submitted_at'], unique=False)
        batch_op.create_index(batch_op.f('ix_info_requests_due_at'), ['due_at'], unique=False)
        batch_op.create_index(batch_op.f('ix_info_requests_status'), ['status'], unique=False)
        batch_op.create_index(batch_op.f('ix_info_requests_case_id'), ['case_id'], unique=False)

    op.create_table('prepublish_checks',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('kind', sa.String(length=10), nullable=False),
    sa.Column('target_id', sa.Integer(), nullable=False),
    sa.Column('state', sa.JSON(), nullable=False),
    sa.Column('outcome', sa.String(length=10), nullable=False),
    sa.Column('reason', sa.Text(), nullable=False),
    sa.Column('decided_by', sa.Integer(), nullable=True),
    sa.Column('decided_at', T, nullable=True),
    sa.Column('text_hash', sa.String(length=64), nullable=False),
    sa.Column('history', sa.JSON(), nullable=False),
    sa.Column('updated_at', T, nullable=False),
    sa.ForeignKeyConstraint(['decided_by'], ['users.id'], ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('kind', 'target_id')
    )
    with op.batch_alter_table('prepublish_checks', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_prepublish_checks_target_id'), ['target_id'], unique=False)

    op.create_table('translations',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('kind', sa.String(length=10), nullable=False),
    sa.Column('target_id', sa.Integer(), nullable=False),
    sa.Column('source_lang', sa.String(length=10), nullable=False),
    sa.Column('target_lang', sa.String(length=10), nullable=False),
    sa.Column('original', sa.Text(), nullable=False),
    sa.Column('translated', sa.Text(), nullable=False),
    sa.Column('engine', sa.String(length=200), nullable=False),
    sa.Column('batch_id', sa.Integer(), nullable=True),
    sa.Column('status', sa.String(length=10), nullable=False),
    sa.Column('error', sa.Text(), nullable=False),
    sa.Column('truncated', sa.Boolean(), nullable=False),
    sa.Column('created_by', sa.Integer(), nullable=True),
    sa.Column('chosen_by', sa.Integer(), nullable=True),
    sa.Column('created_at', T, nullable=False),
    sa.Column('updated_at', T, nullable=False),
    sa.ForeignKeyConstraint(['created_by'], ['users.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['chosen_by'], ['users.id'], ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('translations', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_translations_target_id'), ['target_id'], unique=False)


def downgrade() -> None:
    for t in ('translations', 'prepublish_checks', 'info_requests', 'contact_logs', 'contact_links', 'contact_shares', 'contacts'):
        op.drop_table(t)
