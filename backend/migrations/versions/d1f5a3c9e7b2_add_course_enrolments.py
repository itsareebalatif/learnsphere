"""add course_enrolments

Revision ID: d1f5a3c9e7b2
Revises: c8e41b7a5d92
Create Date: 2026-11-24 10:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = 'd1f5a3c9e7b2'
down_revision: Union[str, Sequence[str], None] = 'c8e41b7a5d92'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'course_enrolments',
        sa.Column('enrolment_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('course_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('student_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('enrolled_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['course_id'], ['courses.course_id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['student_id'], ['users.user_id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('enrolment_id'),
        sa.UniqueConstraint('course_id', 'student_id', name='uq_course_enrolment'),
    )
    op.create_index(op.f('ix_course_enrolments_course_id'), 'course_enrolments', ['course_id'])
    op.create_index(op.f('ix_course_enrolments_student_id'), 'course_enrolments', ['student_id'])


def downgrade() -> None:
    op.drop_index(op.f('ix_course_enrolments_student_id'), table_name='course_enrolments')
    op.drop_index(op.f('ix_course_enrolments_course_id'), table_name='course_enrolments')
    op.drop_table('course_enrolments')
