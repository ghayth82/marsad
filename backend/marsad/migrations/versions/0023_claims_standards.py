"""claims standards (H2a): رابط المقال المنشور والتصنيف الفرعي وبيانات إضافية للحكم (ClaimReview، التصحيحات، المساءلة)،
ونص بحث موحّد للادّعاء يشمل أدلته وأحكامه

Revision ID: 0023_claims_standards
Revises: 0022_security
Create Date: 2026-12-24 11:00:00
"""

import sqlalchemy as sa
from alembic import op


revision = '0023_claims_standards'
down_revision = '0022_security'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('verdicts', schema=None) as batch_op:
        batch_op.add_column(sa.Column('sublabel', sa.String(length=30), nullable=False, server_default=''))
        batch_op.add_column(sa.Column('published_url', sa.String(length=1000), nullable=False, server_default=''))
        batch_op.add_column(sa.Column('meta', sa.JSON(), nullable=True))
    with op.batch_alter_table('claims', schema=None) as batch_op:
        batch_op.add_column(sa.Column('search_norm', sa.Text(), nullable=False, server_default=''))
    _backfill()


def _backfill() -> None:
    """نص البحث الموحّد لكل ادّعاء قائم: الأدلة (عنوانها وملاحظتها) والأحكام (الحكم وتصنيفه الفرعي وشرحه)."""
    from marsad.text import normalize_ar

    bind = op.get_bind()
    parts: dict[int, list[str]] = {}
    for cid, title, note in bind.execute(sa.text("SELECT claim_id, title, note FROM evidence WHERE claim_id IS NOT NULL")):
        parts.setdefault(cid, []).extend([title or "", note or ""])
    for cid, label, expl in bind.execute(sa.text("SELECT claim_id, label, explanation FROM verdicts")):
        parts.setdefault(cid, []).extend([label or "", expl or ""])
    for cid, ps in parts.items():
        blob = normalize_ar(" ".join(x for x in ps if x))[:60000]
        bind.execute(sa.text("UPDATE claims SET search_norm = :s WHERE id = :i"), {"s": blob, "i": cid})


def downgrade() -> None:
    with op.batch_alter_table('claims', schema=None) as batch_op:
        batch_op.drop_column('search_norm')
    with op.batch_alter_table('verdicts', schema=None) as batch_op:
        batch_op.drop_column('meta')
        batch_op.drop_column('published_url')
        batch_op.drop_column('sublabel')
