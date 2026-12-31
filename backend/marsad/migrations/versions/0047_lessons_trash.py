"""lessons_trash: محرّر الدروس، والمحذوفات للصفوف والواجبات والتمارين

Revision ID: 0047_lessons_trash
Revises: 0046_ops
Create Date: 2026-12-31 12:00:00
"""

import sqlalchemy as sa
from alembic import op

from marsad.db import UTCDateTime

revision = '0047_lessons_trash'
down_revision = '0046_ops'
branch_labels = None
depends_on = None

_TABLES = ('training_classes', 'assignments', 'exercises')


def upgrade() -> None:
    for t in _TABLES:
        with op.batch_alter_table(t) as b:
            b.add_column(sa.Column('deleted_at', UTCDateTime(), nullable=True))
            b.add_column(sa.Column('deleted_by', sa.Integer(), nullable=True))
            b.create_foreign_key(f'fk_{t}_deleted_by', 'users', ['deleted_by'], ['id'], ondelete='SET NULL')
        op.create_index(f'ix_{t}_deleted_at', t, ['deleted_at'])
    op.create_table(
        'custom_lessons',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('key', sa.String(length=80), nullable=False),
        sa.Column('builtin_key', sa.String(length=80), nullable=True),
        sa.Column('scope', sa.String(length=8), nullable=False),
        sa.Column('class_ids', sa.JSON(), nullable=False),
        sa.Column('data', sa.JSON(), nullable=False),
        sa.Column('hidden', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('owner_id', sa.Integer(), nullable=True),
        sa.Column('created_at', UTCDateTime(), nullable=False),
        sa.Column('updated_at', UTCDateTime(), nullable=False),
        sa.Column('deleted_at', UTCDateTime(), nullable=True),
        sa.Column('deleted_by', sa.Integer(), nullable=True),
        sa.ForeignKeyConstraint(['owner_id'], ['users.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['deleted_by'], ['users.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_custom_lessons_key', 'custom_lessons', ['key'], unique=True)
    op.create_index('ix_custom_lessons_owner_id', 'custom_lessons', ['owner_id'])
    op.create_index('ix_custom_lessons_deleted_at', 'custom_lessons', ['deleted_at'])


def downgrade() -> None:
    op.drop_table('custom_lessons')
    for t in _TABLES:
        op.drop_index(f'ix_{t}_deleted_at', table_name=t)
        with op.batch_alter_table(t) as b:
            b.drop_constraint(f'fk_{t}_deleted_by', type_='foreignkey')
            b.drop_column('deleted_by')
            b.drop_column('deleted_at')
