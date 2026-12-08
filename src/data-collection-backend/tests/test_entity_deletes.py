"""Deleting videos, gesture classes and gesture types against a real Postgres.

These tests need an empty, migrated database and are skipped without one, e.g.:

    docker run -d --rm --name slep-test-db -e POSTGRES_PASSWORD=postgres -e POSTGRES_DB=slep -p 5499:5432 postgres:17
    DB_HOST=localhost DB_PORT=5499 uv run alembic upgrade head
    TEST_DATABASE_URL=postgresql+psycopg2://postgres:postgres@localhost:5499/slep uv run pytest tests/test_entity_deletes.py

The tables are truncated before every test.
"""
import os

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.crud.gesture_class import GestureClassCrud
from app.dependencies import get_db, get_s3
from app.main import app

DATABASE_URL = os.environ.get("TEST_DATABASE_URL")

db_required = pytest.mark.skipif(not DATABASE_URL, reason="TEST_DATABASE_URL is not set")


class FakeS3:
    def __init__(self):
        self.deleted = []

    def delete(self, key):
        self.deleted.append(key)


@pytest.fixture
def sync_db():
    engine = create_engine(DATABASE_URL)
    with engine.begin() as conn:
        conn.execute(text(
            "TRUNCATE clips, landmarks, videos, gesture_classes, gesture_types, datasets RESTART IDENTITY CASCADE"
        ))
    yield engine
    engine.dispose()


@pytest.fixture
def client(sync_db):
    # NullPool: TestClient runs the app on its own event loop, so connections must not be shared.
    async_engine = create_async_engine(
        DATABASE_URL.replace("+psycopg2", "+asyncpg"), poolclass=NullPool
    )
    sessions = async_sessionmaker(bind=async_engine, class_=AsyncSession, expire_on_commit=False)

    async def test_db():
        async with sessions() as session:
            try:
                yield session
                await session.commit()
            except Exception:
                await session.rollback()
                raise

    s3 = FakeS3()
    app.dependency_overrides[get_db] = test_db
    app.dependency_overrides[get_s3] = lambda: s3
    try:
        yield TestClient(app), s3
    finally:
        app.dependency_overrides.clear()


def seed(engine, clips=2, video_filepath="videos/a.mp4"):
    """One video with a landmark and `clips` clips of gesture class 1 and gesture type 1."""
    with engine.begin() as conn:
        conn.execute(text("INSERT INTO gesture_classes (name) VALUES ('A'), ('unused')"))
        conn.execute(text("INSERT INTO gesture_types (name) VALUES ('static'), ('unused')"))
        video_id = conn.execute(
            text("INSERT INTO videos (name, filepath) VALUES ('a', :path) RETURNING id"),
            {"path": video_filepath},
        ).scalar_one()
        conn.execute(
            text("INSERT INTO landmarks (filepath, landmark_on_video_preview_path, video_id) "
                 "VALUES ('landmarks/a.npy', 'previews/a.mp4', :v)"),
            {"v": video_id},
        )
        for i in range(clips):
            conn.execute(
                text("INSERT INTO clips (start_frame_index, end_frame_index, video_id, gesture_class_id, gesture_type_id) "
                     "VALUES (:s, :e, :v, 1, 1)"),
                {"s": i, "e": i + 5, "v": video_id},
            )
    return video_id


def count(engine, table):
    with engine.connect() as conn:
        return conn.execute(text(f"SELECT count(*) FROM {table}")).scalar_one()


@db_required
def test_delete_video_removes_clips_landmarks_and_files(sync_db, client):
    http, s3 = client
    video_id = seed(sync_db)

    response = http.delete(f"/api/v1/videos/{video_id}")

    assert response.status_code == 204
    assert (count(sync_db, "videos"), count(sync_db, "clips"), count(sync_db, "landmarks")) == (0, 0, 0)
    assert s3.deleted == ["videos/a.mp4", "landmarks/a.npy", "previews/a.mp4"]


@db_required
def test_delete_video_keeps_a_file_another_video_uses(sync_db, client):
    http, s3 = client
    video_id = seed(sync_db)
    with sync_db.begin() as conn:
        conn.execute(text("INSERT INTO videos (name, filepath) VALUES ('copy', 'videos/a.mp4')"))

    response = http.delete(f"/api/v1/videos/{video_id}")

    assert response.status_code == 204
    assert "videos/a.mp4" not in s3.deleted
    assert count(sync_db, "videos") == 1


@db_required
def test_delete_landmark_removes_its_files(sync_db, client):
    http, s3 = client
    seed(sync_db, clips=0)

    response = http.delete("/api/v1/videos/landmarks/1")

    assert response.status_code == 204
    assert count(sync_db, "landmarks") == 0
    assert s3.deleted == ["landmarks/a.npy", "previews/a.mp4"]


def seed_other_class_clip(engine, video_id):
    """A clip of gesture class 2 and gesture type 2, which must survive deleting class/type 1."""
    with engine.begin() as conn:
        conn.execute(
            text("INSERT INTO clips (start_frame_index, end_frame_index, video_id, gesture_class_id, gesture_type_id) "
                 "VALUES (0, 5, :v, 2, 2)"),
            {"v": video_id},
        )


@db_required
@pytest.mark.parametrize("path, table", [("gesture-classes", "gesture_classes"), ("gesture-types", "gesture_types")])
def test_delete_used_gesture_class_or_type_deletes_its_clips(sync_db, client, path, table):
    http, _ = client
    video_id = seed(sync_db, clips=2)
    seed_other_class_clip(sync_db, video_id)

    response = http.delete(f"/api/v1/{path}/1")

    assert response.status_code == 204
    assert count(sync_db, table) == 1
    assert count(sync_db, "clips") == 1  # only the clip of class/type 2 is left
    assert count(sync_db, "videos") == 1


@db_required
@pytest.mark.parametrize("path, table", [("gesture-classes", "gesture_classes"), ("gesture-types", "gesture_types")])
def test_delete_unused_gesture_class_or_type(sync_db, client, path, table):
    http, _ = client
    seed(sync_db, clips=2)

    response = http.delete(f"/api/v1/{path}/2")

    assert response.status_code == 204
    assert count(sync_db, table) == 1
    assert count(sync_db, "clips") == 2


@db_required
def test_moving_a_clip_to_another_gesture_class_keeps_it(sync_db, client):
    # The class/type relationships have no delete-orphan, so changing a clip's class must not delete it.
    http, _ = client
    seed(sync_db, clips=1)

    response = http.patch(
        "/api/v1/videos/clips/1",
        json={"start_frame_index": 0, "end_frame_index": 5, "gesture_class_id": 2, "gesture_type_id": 2},
    )

    assert response.status_code == 200
    assert response.json()["gesture_class"]["id"] == 2
    assert count(sync_db, "clips") == 1


def test_integrity_error_returns_409(monkeypatch):
    async def fake_db():
        yield None

    async def failing_delete(self, gesture_class_id):
        raise IntegrityError("DELETE", {}, Exception("violates foreign key constraint"))

    monkeypatch.setattr(GestureClassCrud, "delete", failing_delete)
    app.dependency_overrides[get_db] = fake_db
    try:
        response = TestClient(app).delete("/api/v1/gesture-classes/1")
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 409
