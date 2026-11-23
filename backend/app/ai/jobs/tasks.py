import uuid

from app.ai.builder import generate_lessons, generate_plan
from app.ai.ingestion import ingest_file
from app.core.celery_app import celery_app


@celery_app.task(name="ai.ingest_file")
def ingest_file_task(file_id: str) -> None:
    ingest_file(uuid.UUID(file_id))


@celery_app.task(name="ai.generate_plan")
def generate_plan_task(course_id: str) -> None:
    generate_plan(uuid.UUID(course_id))


@celery_app.task(name="ai.generate_lessons")
def generate_lessons_task(course_id: str) -> None:
    generate_lessons(uuid.UUID(course_id))
