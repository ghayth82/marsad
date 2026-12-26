"""mcp (O3): خادم MCP للقراءة فقط — لا جداول جديدة

الإعداد («mcp.settings») وأصحاب الرموز («mcp.owners») في جدول الإعدادات القائم، والرموز في api_tokens
بصلاحية «mcp.read». يبقى الترحيل لحفظ تسلسل الإصدارات.

Revision ID: 0041_mcp
Revises: 0040_agents
Create Date: 2026-12-26 12:00:00
"""

revision = '0041_mcp'
down_revision = '0040_agents'
branch_labels = None
depends_on = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
