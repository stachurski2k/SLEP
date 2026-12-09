"""Statistics of a dataset (GET /datasets/{id}/stats) against a real Postgres (see test_entity_deletes)."""
import os

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.dependencies import get_db
from app.main import app

DATABASE_URL = os.environ.get("TEST_DATABASE_URL")

pytestmark = pytest.mark.skipif(not DATABASE_URL, reason="TEST_DATABASE_URL is not set")


@pytest.fixture
def sync_db():
    engine = create_engine(DATABASE_URL)
    with engine.begin() as conn:
        conn.execute(text(
            "TRUNCATE clips, landmarks, videos, gesture_classes, gesture_types, datasets "
            "RESTART IDENTITY CASCADE"
        ))
    yield engine
    engine.dispose()


@pytest.fixture
def client(sync_db):
    async_engine = create_async_engine(DATABASE_URL.replace("+psycopg2", "+asyncpg"), poolclass=NullPool)
    sessions = async_sessionmaker(bind=async_engine, class_=AsyncSession, expire_on_commit=False)

    async def test_db():
        async with sessions() as session:
            yield session

    app.dependency_overrides[get_db] = test_db
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.clear()


def test_stats_count_clips_per_class_of_the_dataset_only(client, sync_db):
    with sync_db.begin() as conn:
        conn.execute(text("INSERT INTO datasets (name, description) VALUES ('D', ''), ('Other', '')"))
        conn.execute(text("INSERT INTO gesture_classes (name) VALUES ('CAT'), ('DOG'), ('UNUSED')"))
        conn.execute(text("INSERT INTO gesture_types (name) VALUES ('T')"))
        # Videos 1-3 in D (video 3 without clips), video 4 in the other dataset.
        # Video c is not measured yet.
        conn.execute(text(
            "INSERT INTO videos (name, filepath, dataset_id, size_bytes) VALUES "
            "('a', 'a.mp4', 1, 1000), ('b', 'b.mp4', 1, 2000), ('c', 'c.mp4', 1, NULL), ('d', 'd.mp4', 2, 5000)"
        ))
        conn.execute(text(
            "INSERT INTO landmarks (filepath, video_id, size_bytes) VALUES "
            "('a.npy', 1, 100), ('c.npy', 3, NULL), ('d.npy', 4, 500)"
        ))
        conn.execute(text(
            "INSERT INTO clips (start_frame_index, end_frame_index, video_id, gesture_class_id, gesture_type_id) "
            "VALUES (0, 1, 1, 2, 1), (2, 3, 1, 2, 1), (0, 1, 2, 2, 1), (0, 1, 2, 1, 1), (0, 1, 4, 1, 1)"
        ))

    stats = client.get("/api/v1/datasets/1/stats").json()

    assert stats == {
        "videos_count": 3,
        "clips_count": 4,
        "videos_without_clips_count": 1,
        "size_bytes": 3100,
        "unmeasured_videos_count": 1,
        # Fewest clips first; classes without clips in the dataset are left out.
        "classes": [
            {"id": 1, "name": "CAT", "clips_count": 1},
            {"id": 2, "name": "DOG", "clips_count": 3},
        ],
    }


def test_stats_of_an_empty_and_of_a_missing_dataset(client, sync_db):
    with sync_db.begin() as conn:
        conn.execute(text("INSERT INTO datasets (name, description) VALUES ('D', '')"))

    assert client.get("/api/v1/datasets/1/stats").json() == {
        "videos_count": 0, "clips_count": 0, "videos_without_clips_count": 0,
        "size_bytes": None, "unmeasured_videos_count": 0, "classes": [],
    }
    assert client.get("/api/v1/datasets/2/stats").status_code == 404
