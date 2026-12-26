"""privacy fixes (Q1، الجولة الرابعة): لا جداول جديدة

الحساسية تُشتق من البيانات نفسها (روابط التحقيق، علامة «سري» في meta، المساحة التجريبية)، وحجز سقف الإنفاق
في جدول الإعدادات القائم. يبقى الترحيل لحفظ تسلسل الإصدارات.

Revision ID: 0042_privacy_fixes
Revises: 0041_mcp
Create Date: 2026-12-27 09:00:00
"""

revision = '0042_privacy_fixes'
down_revision = '0041_mcp'
branch_labels = None
depends_on = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
