"""Filtering the video list (GET /videos/) against a real Postgres (see test_entity_deletes)."""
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
            "TRUNCATE clips, landmarks, videos, gesture_classes, gesture_types, datasets, dc_users "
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


@pytest.fixture
def videos(sync_db):
    with sync_db.begin() as conn:
        conn.execute(text("INSERT INTO datasets (name, description) VALUES ('D', ''), ('Other', '')"))
        conn.execute(text(
            "INSERT INTO dc_users (email, password_hash, role, created_at) VALUES "
            "('anna@example.com', 'x', 'user', now()), ('bob@example.com', 'x', 'user', now())"
        ))
        conn.execute(text("INSERT INTO gesture_classes (name) VALUES ('Dzień dobry'), ('dom'), ('100%')"))
        conn.execute(text("INSERT INTO gesture_types (name) VALUES ('T')"))
        conn.execute(text(
            "INSERT INTO videos (name, filepath, dataset_id) VALUES "
            "('Anna dom', 'a.mp4', 1), ('Bartek', 'b.mp4', 1), ('anna bez klipu', 'c.mp4', 1), "
            "('Anna w innym zbiorze', 'd.mp4', 2), ('procent', 'e.mp4', 1)"
        ))
        # Video 1: dzień dobry x2 and dom; video 2: dom; video 4 (other dataset): dom; video 5: 100%.
        conn.execute(text(
            "INSERT INTO clips (start_frame_index, end_frame_index, video_id, gesture_class_id, gesture_type_id) "
            "VALUES (0, 1, 1, 1, 1), (2, 3, 1, 1, 1), (4, 5, 1, 2, 1), (0, 1, 2, 2, 1), (0, 1, 4, 2, 1), "
            "(0, 1, 5, 3, 1)"
        ))


def names(client, query):
    response = client.get(f"/api/v1/videos/?dataset_id=1&{query}")
    assert response.status_code == 200
    rows = response.json()
    assert response.headers["X-Total-Count"] == str(len(rows))
    return [row["name"] for row in rows]


def test_filters_by_part_of_the_name_ignoring_case(client, videos):
    assert names(client, "name=ANNA") == ["Anna dom", "anna bez klipu"]


def test_filters_by_part_of_a_clip_class(client, videos):
    assert names(client, "gesture_class=DOBR") == ["Anna dom"]
    assert names(client, "gesture_class=dom") == ["Anna dom", "Bartek"]
    # % and _ are plain characters, not wildcards.
    assert names(client, "gesture_class=%25") == ["procent"]


def test_filters_combine_and_unlabeled_keeps_videos_without_clips(client, videos):
    assert names(client, "name=anna&gesture_class=dom") == ["Anna dom"]
    assert names(client, "unlabeled=true") == ["anna bez klipu"]
    assert names(client, "unlabeled=true&name=bartek") == []


def test_list_counts_the_clips_of_each_video(client, videos):
    rows = client.get("/api/v1/videos/?dataset_id=1").json()
    assert [(row["name"], row["clips_count"]) for row in rows] == [
        ("Anna dom", 3), ("Bartek", 1), ("anna bez klipu", 0), ("procent", 1),
    ]


def test_filters_by_part_of_the_author_email(client, videos, sync_db):
    with sync_db.begin() as conn:
        anna, bob = conn.execute(text("SELECT id FROM dc_users ORDER BY email")).scalars().all()
        conn.execute(text("UPDATE videos SET created_by_id = :a WHERE id IN (1, 3)"), {"a": anna})
        conn.execute(text("UPDATE videos SET created_by_id = :b WHERE id = 2"), {"b": bob})

    assert names(client, "author=ANNA@") == ["Anna dom", "anna bez klipu"]
    assert names(client, "author=example.com&unlabeled=true") == ["anna bez klipu"]
    # Videos without a known author never match.
    assert names(client, "author=bob") == ["Bartek"]
