import uuid

import pytest
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from app.ai.ingestion import pipeline as ingest
from app.core import storage
from app.models import ContentChunk, Course, CourseFile
from app.models.enums import FileStatus, Role
from tests.test_extract_chunk import make_pdf


@pytest.fixture()
def env(db, make_user, monkeypatch):
    teacher = make_user("t@x.com", Role.teacher)
    course = Course(teacher_id=teacher.user_id, title="Bio")
    db.add(course)
    db.commit()
    monkeypatch.setattr(ingest, "SessionLocal", sessionmaker(bind=db.get_bind(), expire_on_commit=False))
    monkeypatch.setattr(ingest, "embed", lambda texts: [[0.1] * 384 for _ in texts])
    objects: dict[str, bytes] = {}
    monkeypatch.setattr(storage, "download", lambda path: objects[path])

    def add_file(data: bytes, file_type="pdf") -> CourseFile:
        record = CourseFile(course_id=course.course_id, file_name=f"f.{file_type}", file_type=file_type,
                            file_url=f"{course.course_id}/{uuid.uuid4()}.{file_type}")
        objects[record.file_url] = data
        db.add(record)
        db.commit()
        return record

    return add_file


def _reload(db, record):
    db.expire_all()
    return db.get(CourseFile, record.file_id)


def test_success_stores_ordered_chunks_and_marks_ready(db, env):
    record = env(make_pdf(["alpha page", "beta page"]))
    ingest.ingest_file(record.file_id)
    assert _reload(db, record).status == FileStatus.ready
    chunks = db.scalars(select(ContentChunk).order_by(ContentChunk.position)).all()
    assert [(c.position, c.source_ref) for c in chunks] == [(0, "page 1"), (1, "page 2")]
    assert len(chunks[0].embedding) == 384


def test_rerun_replaces_chunks_instead_of_duplicating(db, env):
    record = env(make_pdf(["alpha"]))
    ingest.ingest_file(record.file_id)
    ingest.ingest_file(record.file_id)
    assert len(db.scalars(select(ContentChunk)).all()) == 1


def test_corrupt_file_fails_with_friendly_message(db, env):
    record = env(b"garbage")
    ingest.ingest_file(record.file_id)
    reloaded = _reload(db, record)
    assert reloaded.status == FileStatus.failed and "PDF" in reloaded.error_message
    assert db.scalars(select(ContentChunk)).all() == []


def test_scanned_pdf_fails_with_hint(db, env):
    record = env(make_pdf(["", ""]))
    ingest.ingest_file(record.file_id)
    assert "scanned" in _reload(db, record).error_message


def test_unexpected_error_is_hidden_from_teacher(db, env, monkeypatch):
    record = env(make_pdf(["alpha"]))
    monkeypatch.setattr(ingest, "embed", lambda texts: (_ for _ in ()).throw(RuntimeError("secret internals")))
    ingest.ingest_file(record.file_id)
    reloaded = _reload(db, record)
    assert reloaded.status == FileStatus.failed and "secret" not in reloaded.error_message


def test_storage_error_marks_failed_not_crash(db, env, monkeypatch):
    record = env(make_pdf(["alpha"]))
    monkeypatch.setattr(storage, "download", lambda path: (_ for _ in ()).throw(OSError("net down")))
    ingest.ingest_file(record.file_id)
    assert _reload(db, record).status == FileStatus.failed


def test_unknown_file_id_is_ignored(env):
    ingest.ingest_file(uuid.uuid4())
