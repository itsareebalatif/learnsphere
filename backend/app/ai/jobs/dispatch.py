"""Run slow AI work in the background: Celery when Redis is configured, FastAPI BackgroundTasks otherwise.

If Redis is configured but unreachable, the job runs in the API process instead of failing the request.
"""

import logging
import uuid

from fastapi import BackgroundTasks

from app.ai.builder import generate_lessons, generate_plan
from app.ai.ingestion import ingest_file
from app.core.config import settings

logger = logging.getLogger(__name__)


def enqueue_ingest(background: BackgroundTasks, file_id: uuid.UUID) -> None:
    if settings.redis_url:
        from app.ai.jobs.tasks import ingest_file_task

        try:
            ingest_file_task.delay(str(file_id))
            return
        except Exception:
            logger.exception("Queue unavailable; processing file %s in the API process", file_id)
    background.add_task(ingest_file, file_id)


def enqueue_plan(background: BackgroundTasks, course_id: uuid.UUID) -> None:
    if settings.redis_url:
        from app.ai.jobs.tasks import generate_plan_task

        try:
            generate_plan_task.delay(str(course_id))
            return
        except Exception:
            logger.exception("Queue unavailable; planning course %s in the API process", course_id)
    background.add_task(generate_plan, course_id)


def enqueue_lessons(background: BackgroundTasks, course_id: uuid.UUID) -> None:
    if settings.redis_url:
        from app.ai.jobs.tasks import generate_lessons_task

        try:
            generate_lessons_task.delay(str(course_id))
            return
        except Exception:
            logger.exception("Queue unavailable; building course %s in the API process", course_id)
    background.add_task(generate_lessons, course_id)
