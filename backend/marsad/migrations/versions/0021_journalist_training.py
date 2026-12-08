"""journalist training: الصحفي والمحرّر يتعلّمان أيضًا — «حل التمارين» في دوريهما الجاهزين (الفريق ف8)

Revision ID: 0021_journalist_training
Revises: 0020_item_when_index
Create Date: 2026-12-08 21:00:00

القواعد الموجودة لا تأخذ الصلاحية تلقائيًا (لأنها من الصلاحيات القديمة المعروفة)، فتُضاف هنا مرة واحدة
للدورين الجاهزين اللذين لا يملكانها. الأدوار المخصصة لا تُمس.
"""

from alembic import op

revision = '0021_journalist_training'
down_revision = '0020_item_when_index'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("INSERT INTO role_permissions (role_id, permission) "
               "SELECT r.id, 'training.participate' FROM roles r "
               "WHERE r.key IN ('journalist', 'editor') AND r.builtin = true AND NOT EXISTS "
               "(SELECT 1 FROM role_permissions rp WHERE rp.role_id = r.id AND rp.permission = 'training.participate')")


def downgrade() -> None:
    pass  # لا تُسحب صلاحية ربما أعطاها المدير بنفسه
