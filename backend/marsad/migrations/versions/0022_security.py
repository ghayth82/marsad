"""security (H1): التحقق بخطوتين دون إيقافه بجلسة وحدها، الجلسات والأجهزة، وتشفير دفتر المصادر لكل مستخدم

Revision ID: 0022_security
Revises: 0021_journalist_training
Create Date: 2026-12-24 10:00:00

- users: totp_pending_secret (السر الجديد حتى يُؤكَّد)، مفاتيح دفتر المصادر، بصمات الأجهزة المعروفة.
- sessions: آخر نشاط، والمفتاح الخاص للدفتر مغلّفًا برمز الجلسة.
- contact_keys: مفتاح كل مصدر مغلّفًا لكل من يحق له قراءته.
المصادر الحالية (مشفّرة بسر البرنامج) لا تُمس هنا: تُنقل إلى التشفير الخاص عند أول دخول بعد الترقية (desk/vault.py).
"""

import sqlalchemy as sa
from alembic import op

import marsad.db

revision = '0022_security'
down_revision = '0021_journalist_training'
branch_labels = None
depends_on = None

T = marsad.db.UTCDateTime(timezone=True)


def upgrade() -> None:
    with op.batch_alter_table('users', schema=None) as b:
        b.add_column(sa.Column('totp_pending_secret', sa.String(length=64), nullable=True))
        b.add_column(sa.Column('contacts_pub', sa.Text(), nullable=True))
        b.add_column(sa.Column('contacts_priv_pw', sa.Text(), nullable=True))
        b.add_column(sa.Column('contacts_priv_rc', sa.Text(), nullable=True))
        b.add_column(sa.Column('known_devices', sa.JSON(), nullable=False, server_default='[]'))
    with op.batch_alter_table('sessions', schema=None) as b:
        b.add_column(sa.Column('last_seen_at', T, nullable=True))
        b.add_column(sa.Column('contacts_key', sa.Text(), nullable=True))
    op.create_table(
        'contact_keys',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('contact_id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('wrapped', sa.Text(), nullable=False),
        sa.Column('created_at', T, nullable=False),
        sa.ForeignKeyConstraint(['contact_id'], ['contacts.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('contact_id', 'user_id'),
    )
    op.create_index(op.f('ix_contact_keys_contact_id'), 'contact_keys', ['contact_id'], unique=False)
    op.create_index(op.f('ix_contact_keys_user_id'), 'contact_keys', ['user_id'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_contact_keys_user_id'), table_name='contact_keys')
    op.drop_index(op.f('ix_contact_keys_contact_id'), table_name='contact_keys')
    op.drop_table('contact_keys')
    with op.batch_alter_table('sessions', schema=None) as b:
        b.drop_column('contacts_key')
        b.drop_column('last_seen_at')
    with op.batch_alter_table('users', schema=None) as b:
        b.drop_column('known_devices')
        b.drop_column('contacts_priv_rc')
        b.drop_column('contacts_priv_pw')
        b.drop_column('contacts_pub')
        b.drop_column('totp_pending_secret')
