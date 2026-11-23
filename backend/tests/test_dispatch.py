import uuid

import pytest
from fastapi import BackgroundTasks

from app.ai.jobs import dispatch, tasks
from app.core.config import settings


class BrokenTask:
    def delay(self, *args):
        raise OSError("redis unreachable")


@pytest.fixture()
def with_redis(monkeypatch):
    monkeypatch.setattr(settings, "redis_url", "rediss://x")


@pytest.mark.parametrize("enqueue,task,fallback", [
    (dispatch.enqueue_ingest, "ingest_file_task", dispatch.ingest_file),
    (dispatch.enqueue_plan, "generate_plan_task", dispatch.generate_plan),
    (dispatch.enqueue_lessons, "generate_lessons_task", dispatch.generate_lessons),
])
def test_unreachable_queue_falls_back_to_the_api_process(with_redis, monkeypatch, enqueue, task, fallback):
    monkeypatch.setattr(tasks, task, BrokenTask())
    background, item = BackgroundTasks(), uuid.uuid4()
    enqueue(background, item)  # must not raise
    assert [(t.func, t.args) for t in background.tasks] == [(fallback, (item,))]


def test_reachable_queue_uses_celery_not_the_api_process(with_redis, monkeypatch):
    sent = []
    monkeypatch.setattr(tasks.generate_plan_task, "delay", lambda *a: sent.append(a))
    background, course_id = BackgroundTasks(), uuid.uuid4()
    dispatch.enqueue_plan(background, course_id)
    assert sent == [(str(course_id),)] and background.tasks == []
