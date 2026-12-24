"""reliability: أسرار التحقق بخطوتين مشفّرة، ورمز الخطوتين لمرة واحدة

Revision ID: 0030_reliability
Revises: 0029_editorial
Create Date: 2026-12-24 21:00:00
"""

import sqlalchemy as sa
from alembic import op

revision = '0030_reliability'
down_revision = '0029_editorial'
branch_labels = None
depends_on = None


def _columns(table: str) -> set[str]:
    return {c["name"] for c in sa.inspect(op.get_bind()).get_columns(table)}


def upgrade() -> None:
    cols = _columns("users")
    with op.batch_alter_table("users") as b:
        # السر مشفّرًا بسر البرنامج أطول من 64 حرفًا
        b.alter_column("totp_secret", type_=sa.String(length=255), existing_type=sa.String(length=64), existing_nullable=True)
        b.alter_column("totp_pending_secret", type_=sa.String(length=255), existing_type=sa.String(length=64),
                       existing_nullable=True)
        if "totp_last_step" not in cols:
            b.add_column(sa.Column("totp_last_step", sa.BigInteger(), nullable=True))
    _encrypt_secrets()


def _encrypt_secrets() -> None:
    """يشفّر الأسرار المحفوظة نصًا (تثبيت قديم). ما تعذّر هنا يُشفَّر عند أول دخول ناجح."""
    try:
        from marsad.auth.totp_store import is_sealed, seal
    except Exception:  # noqa: BLE001 — ترحيل من شيفرة أقدم: يُشفَّر عند الدخول
        return
    conn = op.get_bind()
    users = sa.table("users", sa.column("id", sa.Integer), sa.column("totp_secret", sa.String),
                     sa.column("totp_pending_secret", sa.String))
    rows = conn.execute(sa.select(users.c.id, users.c.totp_secret, users.c.totp_pending_secret)).all()
    for uid, sec, pend in rows:
        vals = {}
        if sec and not is_sealed(sec):
            vals["totp_secret"] = seal(sec)
        if pend and not is_sealed(pend):
            vals["totp_pending_secret"] = seal(pend)
        if vals:
            try:
                conn.execute(sa.update(users).where(users.c.id == uid).values(**vals))
            except Exception:  # noqa: BLE001 — لا يمنع الترقية؛ يُعاد عند الدخول
                pass


def downgrade() -> None:
    try:
        from marsad.auth.totp_store import is_sealed, unseal
    except Exception:  # noqa: BLE001
        is_sealed = unseal = None
    conn = op.get_bind()
    users = sa.table("users", sa.column("id", sa.Integer), sa.column("totp_secret", sa.String),
                     sa.column("totp_pending_secret", sa.String))
    if unseal is not None:  # الإصدار السابق يقرأ السر نصًا
        for uid, sec, pend in conn.execute(sa.select(users.c.id, users.c.totp_secret, users.c.totp_pending_secret)).all():
            vals = {}
            if sec and is_sealed(sec):
                vals["totp_secret"] = unseal(sec)
            if pend and is_sealed(pend):
                vals["totp_pending_secret"] = unseal(pend)
            if vals:
                conn.execute(sa.update(users).where(users.c.id == uid).values(**vals))
    cols = _columns("users")
    with op.batch_alter_table("users") as b:
        if "totp_last_step" in cols:
            b.drop_column("totp_last_step")
        b.alter_column("totp_secret", type_=sa.String(length=64), existing_type=sa.String(length=255), existing_nullable=True)
        b.alter_column("totp_pending_secret", type_=sa.String(length=64), existing_type=sa.String(length=255),
                       existing_nullable=True)
