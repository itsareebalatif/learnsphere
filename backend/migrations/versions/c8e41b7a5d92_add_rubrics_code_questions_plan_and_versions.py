"""add rubrics, code question fields, course plan review and course version snapshots

Revision ID: c8e41b7a5d92
Revises: a3f9c2d17b64
Create Date: 2026-11-23 10:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'c8e41b7a5d92'
down_revision: Union[str, Sequence[str], None] = 'a3f9c2d17b64'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column('courses', sa.Column('plan', sa.JSON(), nullable=True))
    op.add_column('courses', sa.Column('plan_approved', sa.Boolean(), server_default='false', nullable=False))

    op.create_table('rubrics',
    sa.Column('rubric_id', sa.UUID(), nullable=False),
    sa.Column('course_id', sa.UUID(), nullable=False),
    sa.Column('title', sa.String(length=200), nullable=False),
    sa.Column('criteria', sa.JSON(), nullable=False),
    sa.Column('max_score', sa.Float(), nullable=False),
    sa.ForeignKeyConstraint(['course_id'], ['courses.course_id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('rubric_id')
    )
    op.create_index(op.f('ix_rubrics_course_id'), 'rubrics', ['course_id'], unique=False)

    op.add_column('questions', sa.Column('language', sa.String(length=30), nullable=True))
    op.add_column('questions', sa.Column('test_cases', sa.JSON(), nullable=True))
    op.add_column('questions', sa.Column('rubric_id', sa.UUID(), nullable=True))
    op.create_index(op.f('ix_questions_rubric_id'), 'questions', ['rubric_id'], unique=False)
    op.create_foreign_key('fk_questions_rubric_id', 'questions', 'rubrics', ['rubric_id'], ['rubric_id'], ondelete='SET NULL')

    op.create_table('course_versions',
    sa.Column('version_id', sa.UUID(), nullable=False),
    sa.Column('course_id', sa.UUID(), nullable=False),
    sa.Column('version', sa.Integer(), nullable=False),
    sa.Column('snapshot', sa.JSON(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['course_id'], ['courses.course_id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('version_id'),
    sa.UniqueConstraint('course_id', 'version', name='uq_course_version')
    )
    op.create_index(op.f('ix_course_versions_course_id'), 'course_versions', ['course_id'], unique=False)


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index(op.f('ix_course_versions_course_id'), table_name='course_versions')
    op.drop_table('course_versions')
    op.drop_constraint('fk_questions_rubric_id', 'questions', type_='foreignkey')
    op.drop_index(op.f('ix_questions_rubric_id'), table_name='questions')
    op.drop_column('questions', 'rubric_id')
    op.drop_column('questions', 'test_cases')
    op.drop_column('questions', 'language')
    op.drop_index(op.f('ix_rubrics_course_id'), table_name='rubrics')
    op.drop_table('rubrics')
    op.drop_column('courses', 'plan_approved')
    op.drop_column('courses', 'plan')
