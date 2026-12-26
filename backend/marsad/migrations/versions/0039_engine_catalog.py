"""engine_catalog (O1): أسعار النماذج وحدودها، وإعادة المحاولة، وقاموس المصطلحات

Revision ID: 0039_engine_catalog
Revises: 0038_reach
Create Date: 2026-12-26 12:00:00
"""

import sqlalchemy as sa
from alembic import op

from marsad.db import UTCDateTime

revision = '0039_engine_catalog'
down_revision = '0038_reach'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('engines') as b:
        b.add_column(sa.Column('price_source', sa.String(length=12), nullable=False, server_default=''))
        b.add_column(sa.Column('price_date', sa.String(length=10), nullable=False, server_default=''))
        b.add_column(sa.Column('context_limit', sa.Integer(), nullable=True))
        b.add_column(sa.Column('output_limit', sa.Integer(), nullable=True))
    with op.batch_alter_table('engine_batches') as b:
        b.add_column(sa.Column('background', sa.Boolean(), nullable=False, server_default=sa.false()))
    with op.batch_alter_table('engine_runs') as b:
        b.add_column(sa.Column('meta', sa.JSON(), nullable=True))
    op.create_table(
        'glossary_terms',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('kind', sa.String(length=12), nullable=False),
        sa.Column('source_lang', sa.String(length=10), nullable=False),
        sa.Column('target_lang', sa.String(length=10), nullable=False),
        sa.Column('source_term', sa.String(length=300), nullable=False),
        sa.Column('target_term', sa.String(length=300), nullable=False),
        sa.Column('note', sa.Text(), nullable=False),
        sa.Column('status', sa.String(length=12), nullable=False),
        sa.Column('proposed_by', sa.Integer(), nullable=True),
        sa.Column('approved_by', sa.Integer(), nullable=True),
        sa.Column('created_at', UTCDateTime(), nullable=False),
        sa.Column('updated_at', UTCDateTime(), nullable=False),
        sa.ForeignKeyConstraint(['proposed_by'], ['users.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['approved_by'], ['users.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_glossary_terms_status', 'glossary_terms', ['status'])


def downgrade() -> None:
    op.drop_index('ix_glossary_terms_status', table_name='glossary_terms')
    op.drop_table('glossary_terms')
    with op.batch_alter_table('engine_runs') as b:
        b.drop_column('meta')
    with op.batch_alter_table('engine_batches') as b:
        b.drop_column('background')
    with op.batch_alter_table('engines') as b:
        b.drop_column('output_limit')
        b.drop_column('context_limit')
        b.drop_column('price_date')
        b.drop_column('price_source')
