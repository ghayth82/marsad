"""public observatory: النشرة الأسبوعية، مكان الادّعاء وموضوعه، قواعد المواسم، «كيف تحققنا» (الفريق ز5)

Revision ID: 0017_public_observatory
Revises: 0016_classes
Create Date: 2026-12-08 13:00:00
"""

import sqlalchemy as sa
from alembic import op

import marsad.db


revision = '0017_public_observatory'
down_revision = '0016_classes'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('bulletins',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('period_start', marsad.db.UTCDateTime(timezone=True), nullable=False),
    sa.Column('period_end', marsad.db.UTCDateTime(timezone=True), nullable=False),
    sa.Column('local_date', sa.String(length=10), nullable=False),
    sa.Column('title', sa.String(length=300), nullable=False),
    sa.Column('sections', sa.JSON(), nullable=False),
    sa.Column('data', sa.JSON(), nullable=False),
    sa.Column('status', sa.String(length=10), nullable=False),
    sa.Column('auto', sa.Boolean(), nullable=False),
    sa.Column('created_by', sa.Integer(), nullable=True),
    sa.Column('created_at', marsad.db.UTCDateTime(timezone=True), nullable=False),
    sa.Column('updated_by', sa.Integer(), nullable=True),
    sa.Column('updated_at', marsad.db.UTCDateTime(timezone=True), nullable=True),
    sa.Column('approved_by', sa.Integer(), nullable=True),
    sa.Column('approved_at', marsad.db.UTCDateTime(timezone=True), nullable=True),
    sa.ForeignKeyConstraint(['approved_by'], ['users.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['created_by'], ['users.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['updated_by'], ['users.id'], ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('bulletins', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_bulletins_local_date'), ['local_date'], unique=False)
        batch_op.create_index(batch_op.f('ix_bulletins_period_end'), ['period_end'], unique=False)
        batch_op.create_index(batch_op.f('ix_bulletins_status'), ['status'], unique=False)

    op.create_table('claim_places',
    sa.Column('claim_id', sa.Integer(), nullable=False),
    sa.Column('governorate', sa.String(length=20), nullable=False),
    sa.Column('topic', sa.String(length=20), nullable=False),
    sa.Column('auto_governorate', sa.String(length=20), nullable=False),
    sa.Column('auto_topic', sa.String(length=20), nullable=False),
    sa.Column('matched', sa.JSON(), nullable=False),
    sa.Column('manual', sa.Boolean(), nullable=False),
    sa.Column('set_by', sa.Integer(), nullable=True),
    sa.Column('updated_at', marsad.db.UTCDateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['claim_id'], ['claims.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['set_by'], ['users.id'], ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('claim_id')
    )
    with op.batch_alter_table('claim_places', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_claim_places_governorate'), ['governorate'], unique=False)
        batch_op.create_index(batch_op.f('ix_claim_places_topic'), ['topic'], unique=False)

    op.create_table('season_rules',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('name', sa.String(length=120), nullable=False),
    sa.Column('window', sa.JSON(), nullable=False),
    sa.Column('topics', sa.JSON(), nullable=False),
    sa.Column('keywords', sa.JSON(), nullable=False),
    sa.Column('active', sa.Boolean(), nullable=False),
    sa.Column('seeded', sa.String(length=30), nullable=False),
    sa.Column('last_alert_at', marsad.db.UTCDateTime(timezone=True), nullable=True),
    sa.Column('updated_by', sa.Integer(), nullable=True),
    sa.Column('updated_at', marsad.db.UTCDateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['updated_by'], ['users.id'], ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id')
    )

    op.create_table('verification_notes',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('claim_id', sa.Integer(), nullable=False),
    sa.Column('verdict_id', sa.Integer(), nullable=False),
    sa.Column('text', sa.Text(), nullable=False),
    sa.Column('template_text', sa.Text(), nullable=False),
    sa.Column('source', sa.String(length=10), nullable=False),
    sa.Column('batch_id', sa.Integer(), nullable=True),
    sa.Column('status', sa.String(length=10), nullable=False),
    sa.Column('updated_by', sa.Integer(), nullable=True),
    sa.Column('updated_at', marsad.db.UTCDateTime(timezone=True), nullable=False),
    sa.Column('approved_by', sa.Integer(), nullable=True),
    sa.Column('approved_at', marsad.db.UTCDateTime(timezone=True), nullable=True),
    sa.ForeignKeyConstraint(['approved_by'], ['users.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['claim_id'], ['claims.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['updated_by'], ['users.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['verdict_id'], ['verdicts.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('verdict_id')
    )
    with op.batch_alter_table('verification_notes', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_verification_notes_claim_id'), ['claim_id'], unique=False)

    # القواعد الموسمية الجاهزة تُضاف مرة واحدة هنا (لا عند أول طلب، فلا تتكرر من طلبين متزامنين)؛ ما يحذفه المحرر لا يعود
    from datetime import datetime, timezone

    from marsad.observatory.seasons import SEEDED_KEY, SEEDS

    now = datetime.now(timezone.utc)
    rules = sa.table('season_rules', sa.column('name', sa.String), sa.column('window', sa.JSON), sa.column('topics', sa.JSON),
                     sa.column('keywords', sa.JSON), sa.column('active', sa.Boolean), sa.column('seeded', sa.String),
                     sa.column('updated_at', marsad.db.UTCDateTime(timezone=True)))
    op.bulk_insert(rules, [{**s, "active": True, "updated_at": now} for s in SEEDS])
    settings = sa.table('system_settings', sa.column('key', sa.String), sa.column('value', sa.JSON),
                        sa.column('updated_at', marsad.db.UTCDateTime(timezone=True)))
    bind = op.get_bind()
    if bind.execute(sa.select(settings.c.key).where(settings.c.key == SEEDED_KEY)).first() is None:
        op.bulk_insert(settings, [{"key": SEEDED_KEY, "value": True, "updated_at": now}])


def downgrade() -> None:
    with op.batch_alter_table('verification_notes', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_verification_notes_claim_id'))
    op.drop_table('verification_notes')
    op.drop_table('season_rules')
    with op.batch_alter_table('claim_places', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_claim_places_topic'))
        batch_op.drop_index(batch_op.f('ix_claim_places_governorate'))
    op.drop_table('claim_places')
    with op.batch_alter_table('bulletins', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_bulletins_status'))
        batch_op.drop_index(batch_op.f('ix_bulletins_period_end'))
        batch_op.drop_index(batch_op.f('ix_bulletins_local_date'))
    op.drop_table('bulletins')
