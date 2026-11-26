"""add submissions and submission_answers

Revision ID: f3b7c5e9a214
Revises: e2a6b4d8f103
Create Date: 2026-11-24 18:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = 'f3b7c5e9a214'
down_revision: Union[str, Sequence[str], None] = 'e2a6b4d8f103'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'submissions',
        sa.Column('submission_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('student_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('course_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('lesson_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('status', sa.String(length=10), nullable=False),
        sa.Column('score', sa.Float(), nullable=False),
        sa.Column('max_score', sa.Float(), nullable=False),
        sa.Column('submitted_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['student_id'], ['users.user_id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['course_id'], ['courses.course_id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['lesson_id'], ['lessons.lesson_id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('submission_id'),
        sa.UniqueConstraint('student_id', 'lesson_id', name='uq_submission_student_lesson'),
    )
    for col in ('student_id', 'course_id', 'lesson_id'):
        op.create_index(op.f(f'ix_submissions_{col}'), 'submissions', [col])
    op.create_table(
        'submission_answers',
        sa.Column('answer_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('submission_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('question_id', postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column('position', sa.Integer(), nullable=False),
        sa.Column('question_type', sa.String(length=20), nullable=False),
        sa.Column('answer_text', sa.Text(), nullable=False),
        sa.Column('status', sa.String(length=10), nullable=False),
        sa.Column('points_awarded', sa.Float(), nullable=True),
        sa.Column('max_points', sa.Float(), nullable=False),
        sa.Column('is_correct', sa.Boolean(), nullable=True),
        sa.Column('feedback', sa.Text(), nullable=True),
        sa.Column('graded_by', sa.String(length=10), nullable=True),
        sa.ForeignKeyConstraint(['submission_id'], ['submissions.submission_id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['question_id'], ['questions.question_id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('answer_id'),
    )
    op.create_index(op.f('ix_submission_answers_submission_id'), 'submission_answers', ['submission_id'])
    op.create_index(op.f('ix_submission_answers_question_id'), 'submission_answers', ['question_id'])


def downgrade() -> None:
    op.drop_table('submission_answers')
    op.drop_table('submissions')
