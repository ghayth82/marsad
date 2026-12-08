"""classroom fixes: إجابة صُحّحت ثم تغيّرت معايير واجبها تبقى مصحّحة ومقفلة وتُعلَّم «يُعاد التصحيح» (الفريق ف5)

Revision ID: 0019_classroom_fixes
Revises: 0018_security_review
Create Date: 2026-12-08 18:00:00
"""

import sqlalchemy as sa
from alembic import op


revision = '0019_classroom_fixes'
down_revision = '0018_security_review'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('assignment_answers', schema=None) as batch_op:
        batch_op.add_column(sa.Column('needs_regrade', sa.Boolean(), nullable=False, server_default=sa.false()))
    # المدرّس يراجع ولا ينسخ (لا يفتح الادّعاءات أصلًا): تُسحب «training.copy» من دور المدرّس الجاهز
    op.execute("DELETE FROM role_permissions WHERE permission = 'training.copy' AND role_id IN "
               "(SELECT id FROM roles WHERE key = 'teacher' AND builtin = true)")


def downgrade() -> None:
    with op.batch_alter_table('assignment_answers', schema=None) as batch_op:
        batch_op.drop_column('needs_regrade')
