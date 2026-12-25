"""public safety (K1): الصفحات العامة وخصوصية ما يُنشر — ملخص «ما نعرفه / ما لم يُتحقق منه» المعتمد للصفحة المتجددة.
الإعدادات (عنوان الصفحات العامة، الأرقام الرسمية المسموحة) ودور الدليل (مصدر الحكم / أصل الشائعة) في حقول JSON القائمة.

Revision ID: 0033_public_safety
Revises: 0032_desk_features
Create Date: 2026-12-25 12:00:00
"""

import sqlalchemy as sa
from alembic import op

revision = '0033_public_safety'
down_revision = '0032_desk_features'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('crisis_events') as b:
        b.add_column(sa.Column('public_summary', sa.JSON(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('crisis_events') as b:
        b.drop_column('public_summary')
