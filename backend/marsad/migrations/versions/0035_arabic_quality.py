"""arabic quality (K3): نوع «منصة تحقق» للجهات، أرشيف أحكام منصات التحقق، أمثلة فحص جودة التحليل العربي وسجله

Revision ID: 0035_arabic_quality
Revises: 0034_abuse
Create Date: 2026-12-25 12:00:00
"""

import sqlalchemy as sa
from alembic import op

from marsad.db import UTCDateTime

revision = '0035_arabic_quality'
down_revision = '0034_abuse'
branch_labels = None
depends_on = None

# منصات التحقق المقترحة في القائمة الأولى: كانت «مؤسسة» فصار حكمها يُقرأ «مصدرًا أوليًا»
FACTCHECKERS = ("مسبار", "فتبيّنوا", "فتبينوا", "تحقق فرانس برس", "متصدقش", "مرصد أكيد")


def upgrade() -> None:
    op.create_table(
        'factcheck_reviews',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('item_id', sa.Integer(), nullable=True),
        sa.Column('outlet_id', sa.Integer(), nullable=True),
        sa.Column('outlet_name', sa.String(length=200), nullable=False, server_default=''),
        sa.Column('claim_reviewed', sa.Text(), nullable=False, server_default=''),
        sa.Column('rating_text', sa.String(length=200), nullable=False, server_default=''),
        sa.Column('label_suggested', sa.String(length=20), nullable=False, server_default=''),
        sa.Column('url', sa.String(length=1000), nullable=False, server_default=''),
        sa.Column('author', sa.String(length=200), nullable=False, server_default=''),
        sa.Column('image_url', sa.String(length=1000), nullable=False, server_default=''),
        sa.Column('image_phash', sa.String(length=32), nullable=False, server_default=''),
        sa.Column('source', sa.String(length=12), nullable=False, server_default='claimreview'),
        sa.Column('sig', sa.Text(), nullable=False, server_default=''),
        sa.Column('published_at', UTCDateTime(), nullable=True),
        sa.Column('created_at', UTCDateTime(), nullable=False),
        sa.ForeignKeyConstraint(['item_id'], ['items.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['outlet_id'], ['outlets.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id'),
    )
    for col in ('item_id', 'outlet_id', 'url', 'image_phash', 'created_at'):
        op.create_index(f'ix_factcheck_reviews_{col}', 'factcheck_reviews', [col])
    op.create_table(
        'eval_examples',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('task', sa.String(length=24), nullable=False),
        sa.Column('text', sa.Text(), nullable=False, server_default=''),
        sa.Column('expected', sa.JSON(), nullable=False),
        sa.Column('note', sa.String(length=500), nullable=False, server_default=''),
        sa.Column('created_by', sa.Integer(), nullable=True),
        sa.Column('created_at', UTCDateTime(), nullable=False),
        sa.ForeignKeyConstraint(['created_by'], ['users.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_eval_examples_task', 'eval_examples', ['task'])
    op.create_index('ix_eval_examples_created_at', 'eval_examples', ['created_at'])
    op.create_table(
        'eval_runs',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('results', sa.JSON(), nullable=False),
        sa.Column('gold_version', sa.String(length=40), nullable=False, server_default=''),
        sa.Column('examples', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('created_by', sa.Integer(), nullable=True),
        sa.Column('created_at', UTCDateTime(), nullable=False),
        sa.ForeignKeyConstraint(['created_by'], ['users.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_eval_runs_created_at', 'eval_runs', ['created_at'])
    # منصات التحقق المعروفة: نوع «منصة تحقق» (مصدر ثانوي) بدل «مؤسسة»
    outlets = sa.table('outlets', sa.column('name', sa.String), sa.column('kind', sa.String))
    op.execute(outlets.update().where(outlets.c.name.in_(FACTCHECKERS)).where(outlets.c.kind == 'institution')
               .values(kind='factcheck'))
    # وكل «مؤسسة» وسمها المستخدم «تحقق»
    bind = op.get_bind()
    full = sa.table('outlets', sa.column('id', sa.Integer), sa.column('kind', sa.String), sa.column('tags', sa.JSON))
    for oid, tags in bind.execute(sa.select(full.c.id, full.c.tags).where(full.c.kind == 'institution')).all():
        if isinstance(tags, list) and 'تحقق' in tags:
            bind.execute(full.update().where(full.c.id == oid).values(kind='factcheck'))


def downgrade() -> None:
    outlets = sa.table('outlets', sa.column('name', sa.String), sa.column('kind', sa.String))
    op.execute(outlets.update().where(outlets.c.kind == 'factcheck').values(kind='institution'))
    op.drop_table('eval_runs')
    op.drop_table('eval_examples')
    op.drop_table('factcheck_reviews')
