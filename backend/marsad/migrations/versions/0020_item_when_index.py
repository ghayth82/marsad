"""item when index: شاشة الرصد تصفّي وترتّب حسب وقت النشر (وإن لم يُعلن فوقت الرصد) — الفريق ف7

Revision ID: 0020_item_when_index
Revises: 0019_classroom_fixes
Create Date: 2026-12-08 20:00:00

فهرس تعبيري على coalesce(published_at, captured_at) يجعل «اليوم/أمس/هذا الأسبوع» والترتيب سريعين مع ملايين الأخبار.
يعمل في SQLite وPostgreSQL، ولا يُعرَّف في النماذج (يُستثنى في migrate._ours كفهارس الثلاثيات).
"""

import sqlalchemy as sa
from alembic import op

revision = '0020_item_when_index'
down_revision = '0019_classroom_fixes'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(sa.text("CREATE INDEX IF NOT EXISTS ix_items_when ON items ((coalesce(published_at, captured_at)))"))


def downgrade() -> None:
    op.execute(sa.text("DROP INDEX IF EXISTS ix_items_when"))
