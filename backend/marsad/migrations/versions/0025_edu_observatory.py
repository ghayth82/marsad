"""edu & observatory: الخصوصية في المخرجات العامة، الشهادات، الدعوات، الأدوار، المراجعة بين الزملاء (الفريق H3)

Revision ID: 0025_edu_observatory
Revises: 0024_labs_intake
Create Date: 2026-12-24 10:10:00

- النشرة: عدّاد مشاهدات ومشاركات للصفحة العامة (رقمان فقط).
- مكان الادّعاء: كل المحافظات المذكورة، والتصنيف الشهري المقارن (الموضوع العام، نوع المصدر، المنشأ).
- الصف: دور العضو (متدرّب أو مراقب)، وموافقة المدرّس على ذكر اسمه في الشهادات.
- الواجب: الأدلة التي يكشفها المدرّس خطوة بعد خطوة، وتقييم الزملاء.
- الدروس: جولات الإعادة بأسئلة بديلة، والنجاح (2 من 3 من أول محاولة).
- جداول جديدة: الشهادات (رقم تسلسلي يُتحقق منه)، دعوات الصفوف، تقييمات الزملاء، التلميحات.
"""

import sqlalchemy as sa
from alembic import op

import marsad.db

revision = '0025_edu_observatory'
down_revision = '0024_labs_intake'
branch_labels = None
depends_on = None

_T = marsad.db.UTCDateTime(timezone=True)


def upgrade() -> None:
    with op.batch_alter_table('bulletins', schema=None) as b:
        b.add_column(sa.Column('views', sa.Integer(), nullable=False, server_default='0'))
        b.add_column(sa.Column('shares', sa.Integer(), nullable=False, server_default='0'))
    with op.batch_alter_table('claim_places', schema=None) as b:
        b.add_column(sa.Column('governorates', sa.JSON(), nullable=False, server_default='[]'))
        b.add_column(sa.Column('dims', sa.JSON(), nullable=False, server_default='{}'))
    with op.batch_alter_table('training_classes', schema=None) as b:
        b.add_column(sa.Column('cert_show_teacher', sa.Boolean(), nullable=False, server_default=sa.false()))
    with op.batch_alter_table('class_members', schema=None) as b:
        b.add_column(sa.Column('role', sa.String(length=10), nullable=False, server_default='student'))
    with op.batch_alter_table('assignments', schema=None) as b:
        b.add_column(sa.Column('released', sa.JSON(), nullable=False, server_default='{}'))
        b.add_column(sa.Column('peer_review', sa.Boolean(), nullable=False, server_default=sa.false()))
    with op.batch_alter_table('lesson_progress', schema=None) as b:
        b.add_column(sa.Column('round', sa.Integer(), nullable=False, server_default='0'))
        b.add_column(sa.Column('round_started_at', _T, nullable=True))
        b.add_column(sa.Column('best_first', sa.Integer(), nullable=False, server_default='0'))
        b.add_column(sa.Column('passed_at', _T, nullable=True))
        b.add_column(sa.Column('history', sa.JSON(), nullable=False, server_default='[]'))

    op.create_table(
        'certificates',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('code', sa.String(length=20), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=True),
        sa.Column('name', sa.String(length=200), nullable=False),
        sa.Column('kind', sa.String(length=20), nullable=False),
        sa.Column('lessons', sa.JSON(), nullable=False),
        sa.Column('class_name', sa.String(length=200), nullable=False),
        sa.Column('teacher_name', sa.String(length=200), nullable=False),
        sa.Column('issued_at', _T, nullable=False),
        sa.Column('revoked', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_certificates_code', 'certificates', ['code'], unique=True)
    op.create_index('ix_certificates_user_id', 'certificates', ['user_id'], unique=False)

    op.create_table(
        'class_invites',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('class_id', sa.Integer(), nullable=False),
        sa.Column('email', sa.String(length=200), nullable=False),
        sa.Column('full_name', sa.String(length=200), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=True),
        sa.Column('status', sa.String(length=16), nullable=False),
        sa.Column('token', sa.String(length=64), nullable=False),
        sa.Column('created_by', sa.Integer(), nullable=True),
        sa.Column('created_at', _T, nullable=False),
        sa.Column('decided_at', _T, nullable=True),
        sa.ForeignKeyConstraint(['class_id'], ['training_classes.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['created_by'], ['users.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_class_invites_class_id', 'class_invites', ['class_id'], unique=False)
    op.create_index('ix_class_invites_email', 'class_invites', ['email'], unique=False)
    op.create_index('ix_class_invites_user_id', 'class_invites', ['user_id'], unique=False)
    op.create_index('ix_class_invites_status', 'class_invites', ['status'], unique=False)
    op.create_index('ix_class_invites_token', 'class_invites', ['token'], unique=True)

    op.create_table(
        'peer_reviews',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('assignment_id', sa.Integer(), nullable=False),
        sa.Column('answer_id', sa.Integer(), nullable=False),
        sa.Column('reviewer_id', sa.Integer(), nullable=False),
        sa.Column('scores', sa.JSON(), nullable=False),
        sa.Column('comment', sa.Text(), nullable=False),
        sa.Column('created_at', _T, nullable=False),
        sa.Column('submitted_at', _T, nullable=True),
        sa.ForeignKeyConstraint(['assignment_id'], ['assignments.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['answer_id'], ['assignment_answers.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['reviewer_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('answer_id', 'reviewer_id'),
    )
    op.create_index('ix_peer_reviews_assignment_id', 'peer_reviews', ['assignment_id'], unique=False)
    op.create_index('ix_peer_reviews_answer_id', 'peer_reviews', ['answer_id'], unique=False)
    op.create_index('ix_peer_reviews_reviewer_id', 'peer_reviews', ['reviewer_id'], unique=False)

    op.create_table(
        'hint_uses',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('exercise_id', sa.Integer(), nullable=False),
        sa.Column('context', sa.String(length=12), nullable=False),
        sa.Column('ref_id', sa.Integer(), nullable=False),
        sa.Column('n', sa.Integer(), nullable=False),
        sa.Column('updated_at', _T, nullable=False),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['exercise_id'], ['exercises.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('user_id', 'exercise_id', 'context', 'ref_id'),
    )
    op.create_index('ix_hint_uses_user_id', 'hint_uses', ['user_id'], unique=False)


def downgrade() -> None:
    for t in ('hint_uses', 'peer_reviews', 'class_invites', 'certificates'):
        op.drop_table(t)
    with op.batch_alter_table('lesson_progress', schema=None) as b:
        for c in ('history', 'passed_at', 'best_first', 'round_started_at', 'round'):
            b.drop_column(c)
    with op.batch_alter_table('assignments', schema=None) as b:
        b.drop_column('peer_review')
        b.drop_column('released')
    with op.batch_alter_table('class_members', schema=None) as b:
        b.drop_column('role')
    with op.batch_alter_table('training_classes', schema=None) as b:
        b.drop_column('cert_show_teacher')
    with op.batch_alter_table('claim_places', schema=None) as b:
        b.drop_column('dims')
        b.drop_column('governorates')
    with op.batch_alter_table('bulletins', schema=None) as b:
        b.drop_column('shares')
        b.drop_column('views')
