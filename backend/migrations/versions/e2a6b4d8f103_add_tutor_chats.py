"""add tutor_chats and tutor_messages

Revision ID: e2a6b4d8f103
Revises: d1f5a3c9e7b2
Create Date: 2026-11-24 14:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = 'e2a6b4d8f103'
down_revision: Union[str, Sequence[str], None] = 'd1f5a3c9e7b2'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'tutor_chats',
        sa.Column('chat_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('student_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('course_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['student_id'], ['users.user_id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['course_id'], ['courses.course_id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('chat_id'),
        sa.UniqueConstraint('student_id', 'course_id', name='uq_tutor_chat_student_course'),
    )
    op.create_index(op.f('ix_tutor_chats_student_id'), 'tutor_chats', ['student_id'])
    op.create_index(op.f('ix_tutor_chats_course_id'), 'tutor_chats', ['course_id'])
    op.create_table(
        'tutor_messages',
        sa.Column('message_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('chat_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('role', sa.String(length=10), nullable=False),
        sa.Column('content', sa.Text(), nullable=False),
        sa.Column('sources', sa.JSON(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['chat_id'], ['tutor_chats.chat_id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('message_id'),
    )
    op.create_index(op.f('ix_tutor_messages_chat_id'), 'tutor_messages', ['chat_id'])


def downgrade() -> None:
    op.drop_index(op.f('ix_tutor_messages_chat_id'), table_name='tutor_messages')
    op.drop_table('tutor_messages')
    op.drop_index(op.f('ix_tutor_chats_course_id'), table_name='tutor_chats')
    op.drop_index(op.f('ix_tutor_chats_student_id'), table_name='tutor_chats')
    op.drop_table('tutor_chats')
