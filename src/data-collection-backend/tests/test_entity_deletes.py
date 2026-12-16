"""Deleting videos, gesture classes, gesture types and datasets against a real Postgres.

These tests need an empty, migrated database and are skipped without one, e.g.:

    docker run -d --rm --name slep-test-db -e POSTGRES_PASSWORD=postgres -e POSTGRES_DB=slep -p 5499:5432 postgres:17
    DB_HOST=localhost DB_PORT=5499 uv run alembic upgrade head
    TEST_DATABASE_URL=postgresql+psycopg2://postgres:postgres@localhost:5499/slep uv run pytest tests/test_entity_deletes.py

The tables are truncated before every test.
"""
import asyncio
import os

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.crud.gesture_class import GestureClassCrud
from app.crud.import_video_job import ImportVideoJobCrud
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
            "TRUNCATE clips, landmarks, videos, gesture_classes, gesture_types, datasets, "
            "export_dataset_jobs, exported_datasets, import_video_jobs, import_dataset_jobs "
            "RESTART IDENTITY CASCADE"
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


def seed_datasets(engine):
    """Dataset 1 with two videos (one landmark and one clip each) and dataset 2 with one video."""
    with engine.begin() as conn:
        conn.execute(text("INSERT INTO datasets (name, description) VALUES ('first', ''), ('second', '')"))
        conn.execute(text("INSERT INTO gesture_classes (name) VALUES ('A')"))
        conn.execute(text("INSERT INTO gesture_types (name) VALUES ('static')"))
        for name, dataset_id in [("a", 1), ("b", 1), ("c", 2)]:
            video_id = conn.execute(
                text("INSERT INTO videos (name, filepath, dataset_id) VALUES (:n, :p, :d) RETURNING id"),
                {"n": name, "p": f"videos/{name}.mp4", "d": dataset_id},
            ).scalar_one()
            conn.execute(
                text("INSERT INTO landmarks (filepath, video_id) VALUES (:p, :v)"),
                {"p": f"landmarks/{name}.npy", "v": video_id},
            )
            conn.execute(
                text("INSERT INTO clips (start_frame_index, end_frame_index, video_id, gesture_class_id, gesture_type_id) "
                     "VALUES (0, 5, :v, 1, 1)"),
                {"v": video_id},
            )


def add_export_job(engine, status, dataset_id=1, with_result=False):
    with engine.begin() as conn:
        exported_id = None
        if with_result:
            exported_id = conn.execute(
                text("INSERT INTO exported_datasets (filepath, videos_count, created_at, original_dataset_id, "
                     "original_dataset_name, original_dataset_description) "
                     "VALUES ('exports/1.zip', 2, now(), :d, 'first', '') RETURNING id"),
                {"d": dataset_id},
            ).scalar_one()
        conn.execute(
            text("INSERT INTO export_dataset_jobs (original_dataset_id, status, created_at, updated_at, exported_dataset_id) "
                 "VALUES (:d, :s, now(), now(), :e)"),
            {"d": dataset_id, "s": status, "e": exported_id},
        )


@db_required
def test_delete_dataset_keeps_its_videos_by_default(sync_db, client):
    http, s3 = client
    seed_datasets(sync_db)

    response = http.delete("/api/v1/datasets/1")

    assert response.status_code == 204
    assert count(sync_db, "datasets") == 1
    assert (count(sync_db, "videos"), count(sync_db, "clips"), count(sync_db, "landmarks")) == (3, 3, 3)
    with sync_db.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM videos WHERE dataset_id IS NULL")).scalar_one() == 2
    assert s3.deleted == []


@db_required
def test_delete_dataset_with_videos(sync_db, client):
    http, s3 = client
    seed_datasets(sync_db)

    response = http.delete("/api/v1/datasets/1?delete_videos=true")

    assert response.status_code == 204
    assert (count(sync_db, "videos"), count(sync_db, "clips"), count(sync_db, "landmarks")) == (1, 1, 1)
    assert sorted(s3.deleted) == ["landmarks/a.npy", "landmarks/b.npy", "videos/a.mp4", "videos/b.mp4"]


@db_required
@pytest.mark.parametrize("status", ["in_queue", "processing"])
def test_delete_dataset_being_exported_returns_409(sync_db, client, status):
    http, s3 = client
    seed_datasets(sync_db)
    add_export_job(sync_db, status)

    response = http.delete("/api/v1/datasets/1?delete_videos=true")

    assert response.status_code == 409
    assert "export" in response.json()["detail"]
    assert (count(sync_db, "datasets"), count(sync_db, "videos")) == (2, 3)
    assert s3.deleted == []


@db_required
def test_delete_dataset_keeps_finished_exports_and_drops_failed_ones(sync_db, client):
    http, _ = client
    seed_datasets(sync_db)
    add_export_job(sync_db, "done", with_result=True)
    add_export_job(sync_db, "error")

    response = http.delete("/api/v1/datasets/1")

    assert response.status_code == 204
    jobs = http.get("/api/v1/export-dataset-jobs/").json()
    assert [(job["status"], job["original_dataset_id"], job["dataset_name"]) for job in jobs] == [
        ("done", None, "first")
    ]
    assert count(sync_db, "exported_datasets") == 1


@db_required
def test_export_of_deleted_dataset_returns_409(sync_db, client):
    http, _ = client

    response = http.post("/api/v1/export-dataset-jobs/", json={"original_dataset_id": 99})

    assert response.status_code == 409
    assert count(sync_db, "export_dataset_jobs") == 0


@db_required
def test_list_unassigned_videos(sync_db, client):
    http, _ = client
    seed_datasets(sync_db)
    http.delete("/api/v1/datasets/1")

    videos = http.get("/api/v1/videos/?unassigned=true").json()

    assert [video["name"] for video in videos] == ["a", "b"]
    assert http.get("/api/v1/videos/?unassigned=true&dataset_id=2").status_code == 400


@db_required
def test_assign_unassigned_videos_to_dataset(sync_db, client):
    http, _ = client
    seed_datasets(sync_db)
    http.delete("/api/v1/datasets/1")

    response = http.post("/api/v1/datasets/2/videos", json={"video_ids": [1, 2, 2]})

    assert response.status_code == 204
    assert http.get("/api/v1/videos/?unassigned=true").json() == []
    assert [video["name"] for video in http.get("/api/v1/videos/?dataset_id=2").json()] == ["a", "b", "c"]
    # Assigning again to the same dataset is a no-op.
    assert http.post("/api/v1/datasets/2/videos", json={"video_ids": [1]}).status_code == 204


@db_required
def test_assign_refuses_moving_videos_between_datasets(sync_db, client):
    http, _ = client
    seed_datasets(sync_db)
    with sync_db.begin() as conn:
        conn.execute(text("UPDATE videos SET dataset_id = NULL WHERE id = 1"))

    response = http.post("/api/v1/datasets/2/videos", json={"video_ids": [1, 2]})

    assert response.status_code == 409
    assert "[2]" in response.json()["detail"]
    # Nothing was assigned, not even the unassigned video.
    assert len(http.get("/api/v1/videos/?unassigned=true").json()) == 1


@db_required
@pytest.mark.parametrize("dataset_id, video_ids", [(99, [1]), (2, [1, 99])])
def test_assign_to_missing_dataset_or_videos_returns_404(sync_db, client, dataset_id, video_ids):
    http, _ = client
    seed_datasets(sync_db)
    with sync_db.begin() as conn:
        conn.execute(text("UPDATE videos SET dataset_id = NULL WHERE id = 1"))

    response = http.post(f"/api/v1/datasets/{dataset_id}/videos", json={"video_ids": video_ids})

    assert response.status_code == 404
    assert len(http.get("/api/v1/videos/?unassigned=true").json()) == 1


@db_required
def test_bulk_delete_videos(sync_db, client):
    http, s3 = client
    seed_datasets(sync_db)

    response = http.post("/api/v1/videos/bulk-delete", json={"video_ids": [1, 3, 3]})

    assert response.status_code == 204
    assert (count(sync_db, "videos"), count(sync_db, "clips"), count(sync_db, "landmarks")) == (1, 1, 1)
    assert sorted(s3.deleted) == ["landmarks/a.npy", "landmarks/c.npy", "videos/a.mp4", "videos/c.mp4"]


@db_required
def test_bulk_delete_with_a_missing_video_deletes_nothing(sync_db, client):
    http, s3 = client
    seed_datasets(sync_db)

    response = http.post("/api/v1/videos/bulk-delete", json={"video_ids": [1, 99]})

    assert response.status_code == 404
    assert "[99]" in response.json()["detail"]
    assert count(sync_db, "videos") == 3
    assert s3.deleted == []


@db_required
def test_list_videos_pages_with_total_count(sync_db, client):
    http, _ = client
    with sync_db.begin() as conn:
        conn.execute(text("INSERT INTO datasets (name, description) VALUES ('d', '')"))
        for index in range(5):
            conn.execute(
                text("INSERT INTO videos (name, filepath, dataset_id) VALUES (:n, 'videos/x.mp4', 1)"),
                {"n": f"v{index}"},
            )
        conn.execute(text("INSERT INTO videos (name, filepath) VALUES ('loose', 'videos/y.mp4')"))

    response = http.get("/api/v1/videos/?dataset_id=1&page=1&limit=2")

    assert [video["name"] for video in response.json()] == ["v2", "v3"]
    assert response.headers["X-Total-Count"] == "5"
    assert http.get("/api/v1/videos/?unassigned=true").headers["X-Total-Count"] == "1"
    # Past the last page: no rows, the total still tells where the pages end.
    past_end = http.get("/api/v1/videos/?dataset_id=1&page=3&limit=2")
    assert (past_end.json(), past_end.headers["X-Total-Count"]) == ([], "5")


@db_required
def test_list_clips_in_timeline_order_and_pages(sync_db, client):
    http, _ = client
    video_id = seed(sync_db, clips=0)
    with sync_db.begin() as conn:
        for start in (30, 10, 20):
            conn.execute(
                text("INSERT INTO clips (start_frame_index, end_frame_index, video_id, gesture_class_id, "
                     "gesture_type_id) VALUES (:s, :e, :v, 1, 1)"),
                {"s": start, "e": start + 5, "v": video_id},
            )

    every_clip = http.get(f"/api/v1/videos/{video_id}/clips")
    second_page = http.get(f"/api/v1/videos/{video_id}/clips?page=1&limit=2")

    assert [clip["start_frame_index"] for clip in every_clip.json()] == [10, 20, 30]
    assert [clip["start_frame_index"] for clip in second_page.json()] == [30]
    assert second_page.headers["X-Total-Count"] == "3"


@db_required
@pytest.mark.parametrize("query", ["page=-1", "limit=0", "limit=201"])
def test_list_videos_rejects_invalid_paging(sync_db, client, query):
    http, _ = client
    assert http.get(f"/api/v1/videos/?{query}").status_code == 422


@db_required
def test_list_imports_of_a_dataset_newest_first(sync_db, client):
    http, _ = client
    with sync_db.begin() as conn:
        for name, dataset_id, status in [("a", 1, "done"), ("b", 2, "in_queue"), ("c", 1, "error"),
                                         ("d", 1, "processing"), ("e", 1, "in_queue")]:
            conn.execute(
                text("INSERT INTO import_video_jobs (status, created_at, updated_at, video_name, "
                     "video_filepath, video_description, dataset_id) "
                     "VALUES (:s, now(), now(), :n, 'videos/x.mp4', '', :d)"),
                {"n": name, "d": dataset_id, "s": status},
            )

    def names(query):
        return [job["video_name"] for job in http.get(f"/api/v1/import-video-jobs/?{query}").json()]

    assert names("dataset_id=1") == ["e", "d", "c", "a"]
    # Unfinished: queued, processing or failed.
    assert names("dataset_id=1&unfinished=true") == ["e", "d", "c"]
    assert len(names("")) == 5


@db_required
def test_source_file_is_used_by_other_imports_unless_they_failed(sync_db):
    with sync_db.begin() as conn:
        for status, path in [("in_queue", "videos/own.mp4"), ("error", "videos/shared.mp4"),
                             ("in_queue", "videos/shared.mp4")]:
            conn.execute(
                text("INSERT INTO import_video_jobs (status, created_at, updated_at, video_name, "
                     "video_filepath, video_description) VALUES (:s, now(), now(), 'a', :p, '')"),
                {"s": status, "p": path},
            )

    async def used(key, job_id):
        engine = create_async_engine(DATABASE_URL.replace("+psycopg2", "+asyncpg"), poolclass=NullPool)
        async with AsyncSession(engine) as session:
            result = await ImportVideoJobCrud(session).is_file_used_by_other_jobs(key, job_id)
        await engine.dispose()
        return result

    # Job 1 reads videos/own.mp4 alone; jobs 2 (failed) and 3 (queued) share videos/shared.mp4.
    assert asyncio.run(used("videos/own.mp4", 1)) is False
    assert asyncio.run(used("videos/shared.mp4", 2)) is True
    assert asyncio.run(used("videos/shared.mp4", 3)) is False  # the other job failed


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
