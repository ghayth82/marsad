"""visual verification tools (reverse image search, keyframes, place and time): no schema change

Revision ID: 0013_visual_tools
Revises: 0012
Create Date: 2026-12-08 12:00:00

أدوات التحقق البصري لا تحتاج جداول جديدة: اللقطات المفتاحية سجلات MediaFile بنوع keyframe، وحساب
«المكان والوقت» دليل في جدول evidence (حقل data). الملف يحفظ تسلسل الترحيلات خطيًا بين فرق 8 ديسمبر.
"""

revision = '0013_visual_tools'
down_revision = '0012'
branch_labels = None
depends_on = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
