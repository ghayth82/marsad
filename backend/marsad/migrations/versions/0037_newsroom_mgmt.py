"""newsroom management (K5): المشاريع والمنح، المكاتب، المناوبات وتسليمها، مسارات تدريب الفريق، «نعمل عليها» مع الشركاء

الإعدادات (السياسة التحريرية، الأهداف، بلد غرفة الأخبار، الشفافية المنظمة، فترة التجربة) في system_settings.

Revision ID: 0037_newsroom_mgmt
Revises: 0036_field_ops
Create Date: 2026-12-25 14:00:00
"""

import sqlalchemy as sa
from alembic import op

from marsad.db import UTCDateTime

revision = '0037_newsroom_mgmt'
down_revision = '0036_field_ops'
branch_labels = None
depends_on = None


def _user_fk(col: str, ondelete: str = 'SET NULL'):
    return sa.ForeignKeyConstraint([col], ['users.id'], ondelete=ondelete)


def upgrade() -> None:
    op.create_table(
        'projects',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('name', sa.String(length=200), nullable=False),
        sa.Column('funder', sa.String(length=200), nullable=False),
        sa.Column('starts_on', sa.String(length=10), nullable=False),
        sa.Column('ends_on', sa.String(length=10), nullable=False),
        sa.Column('rules', sa.JSON(), nullable=False),
        sa.Column('note', sa.Text(), nullable=False),
        sa.Column('active', sa.Boolean(), nullable=False),
        sa.Column('created_by', sa.Integer(), nullable=True),
        sa.Column('created_at', UTCDateTime(timezone=True), nullable=False),
        _user_fk('created_by'),
        sa.PrimaryKeyConstraint('id'),
        if_not_exists=True,
    )
    op.create_table(
        'project_links',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('project_id', sa.Integer(), nullable=False),
        sa.Column('kind', sa.String(length=16), nullable=False),
        sa.Column('target_id', sa.Integer(), nullable=False),
        sa.Column('auto', sa.Boolean(), nullable=False),
        sa.Column('created_by', sa.Integer(), nullable=True),
        sa.Column('created_at', UTCDateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['project_id'], ['projects.id'], ondelete='CASCADE'),
        _user_fk('created_by'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('project_id', 'kind', 'target_id'),
        if_not_exists=True,
    )
    op.create_index('ix_project_links_project_id', 'project_links', ['project_id'], if_not_exists=True)
    op.create_index('ix_project_links_kind', 'project_links', ['kind'], if_not_exists=True)
    op.create_index('ix_project_links_target_id', 'project_links', ['target_id'], if_not_exists=True)
    op.create_table(
        'desks',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('name', sa.String(length=120), nullable=False),
        sa.Column('lang', sa.String(length=5), nullable=False),
        sa.Column('rules', sa.JSON(), nullable=False),
        sa.Column('sla', sa.JSON(), nullable=False),
        sa.Column('created_at', UTCDateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint('id'),
        if_not_exists=True,
    )
    op.create_table(
        'desk_members',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('desk_id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('approver', sa.Boolean(), nullable=False),
        sa.ForeignKeyConstraint(['desk_id'], ['desks.id'], ondelete='CASCADE'),
        _user_fk('user_id', 'CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('desk_id', 'user_id'),
        if_not_exists=True,
    )
    op.create_index('ix_desk_members_desk_id', 'desk_members', ['desk_id'], if_not_exists=True)
    op.create_index('ix_desk_members_user_id', 'desk_members', ['user_id'], if_not_exists=True)
    op.create_table(
        'shift_slots',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('kind', sa.String(length=8), nullable=False),
        sa.Column('weekday', sa.Integer(), nullable=False),
        sa.Column('start_min', sa.Integer(), nullable=False),
        sa.Column('end_min', sa.Integer(), nullable=False),
        sa.Column('date_from', sa.String(length=10), nullable=False),
        sa.Column('date_to', sa.String(length=10), nullable=False),
        sa.Column('note', sa.String(length=300), nullable=False),
        _user_fk('user_id', 'CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        if_not_exists=True,
    )
    op.create_index('ix_shift_slots_user_id', 'shift_slots', ['user_id'], if_not_exists=True)
    op.create_table(
        'handoffs',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('author_id', sa.Integer(), nullable=True),
        sa.Column('to_user_id', sa.Integer(), nullable=True),
        sa.Column('note', sa.Text(), nullable=False),
        sa.Column('snapshot', sa.JSON(), nullable=False),
        sa.Column('created_at', UTCDateTime(timezone=True), nullable=False),
        sa.Column('received_by', sa.Integer(), nullable=True),
        sa.Column('received_at', UTCDateTime(timezone=True), nullable=True),
        _user_fk('author_id'),
        _user_fk('to_user_id'),
        _user_fk('received_by'),
        sa.PrimaryKeyConstraint('id'),
        if_not_exists=True,
    )
    op.create_index('ix_handoffs_author_id', 'handoffs', ['author_id'], if_not_exists=True)
    op.create_index('ix_handoffs_to_user_id', 'handoffs', ['to_user_id'], if_not_exists=True)
    op.create_index('ix_handoffs_created_at', 'handoffs', ['created_at'], if_not_exists=True)
    op.create_table(
        'staff_training',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('track', sa.String(length=20), nullable=False),
        sa.Column('step', sa.String(length=40), nullable=False),
        sa.Column('done_at', UTCDateTime(timezone=True), nullable=False),
        sa.Column('by', sa.Integer(), nullable=True),
        sa.Column('cert_no', sa.String(length=40), nullable=False),
        _user_fk('user_id', 'CASCADE'),
        _user_fk('by'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('user_id', 'track', 'step'),
        if_not_exists=True,
    )
    op.create_index('ix_staff_training_user_id', 'staff_training', ['user_id'], if_not_exists=True)
    op.create_table(
        'coalition_items',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('direction', sa.String(length=4), nullable=False),
        sa.Column('claim_id', sa.Integer(), nullable=True),
        sa.Column('feed_id', sa.Integer(), nullable=True),
        sa.Column('ext_id', sa.String(length=300), nullable=False),
        sa.Column('text', sa.Text(), nullable=False),
        sa.Column('norm', sa.Text(), nullable=False),
        sa.Column('status', sa.String(length=12), nullable=False),
        sa.Column('shared_with', sa.JSON(), nullable=False),
        sa.Column('created_by', sa.Integer(), nullable=True),
        sa.Column('created_at', UTCDateTime(timezone=True), nullable=False),
        sa.Column('updated_at', UTCDateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['claim_id'], ['claims.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['feed_id'], ['partner_feeds.id'], ondelete='CASCADE'),
        _user_fk('created_by'),
        sa.PrimaryKeyConstraint('id'),
        if_not_exists=True,
    )
    op.create_index('ix_coalition_items_direction', 'coalition_items', ['direction'], if_not_exists=True)
    op.create_index('ix_coalition_items_claim_id', 'coalition_items', ['claim_id'], if_not_exists=True)
    op.create_index('ix_coalition_items_feed_id', 'coalition_items', ['feed_id'], if_not_exists=True)


def downgrade() -> None:
    for t in ('coalition_items', 'staff_training', 'handoffs', 'shift_slots', 'desk_members', 'desks', 'project_links', 'projects'):
        op.drop_table(t, if_exists=True)
