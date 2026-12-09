"""Recomputing the landmarks of existing videos against a real Postgres (see test_entity_deletes)."""
from types import SimpleNamespace

import numpy as np
import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.services import video as video_service
from app.workers import tasks
from tests.test_entity_deletes import DATABASE_URL, client, count, db_required, seed, sync_db  # noqa: F401


@pytest.fixture
def queued(monkeypatch):
    """Job ids handed to Celery by the endpoint (no broker in the tests)."""
    job_ids = []
    monkeypatch.setattr(
        video_service,
        "recompute_landmarks",
        SimpleNamespace(name="recompute_landmarks", delay=job_ids.append),
    )
    return job_ids


def seed_videos(engine, count_=2):
    for index in range(count_):
        with engine.begin() as conn:
            conn.execute(
                text("INSERT INTO videos (name, filepath) VALUES (:name, :path)"),
                {"name": f"v{index + 1}", "path": f"videos/v{index + 1}.mp4"},
            )


def insert_job(engine, video_id, status):
    with engine.begin() as conn:
        conn.execute(
            text("INSERT INTO landmark_jobs (video_id, status, created_at, updated_at) "
                 "VALUES (:v, :s, now(), now())"),
            {"v": video_id, "s": status},
        )


@db_required
def test_recompute_queues_a_job_per_video_and_lists_its_status(sync_db, client, queued):
    http, _ = client
    seed_videos(sync_db)

    response = http.post("/api/v1/videos/recompute-landmarks", json={"video_ids": [1, 2, 2]})

    assert response.status_code == 202
    jobs = response.json()
    assert [job["video_id"] for job in jobs] == [1, 2]
    assert queued == [job["id"] for job in jobs]
    videos = http.get("/api/v1/videos/").json()
    assert [video["landmarks_job"]["status"] for video in videos] == ["in_queue", "in_queue"]
    # The editor falls back to the stored length for recordings whose file stores none.
    assert [video["total_length_seconds"] for video in videos] == [0, 0]
    assert http.get("/api/v1/videos/1").json()["landmarks_job"]["status"] == "in_queue"


@db_required
@pytest.mark.parametrize("status", ["in_queue", "processing"])
def test_recompute_of_a_video_already_recomputing_is_rejected(sync_db, client, queued, status):
    http, _ = client
    seed_videos(sync_db)
    insert_job(sync_db, 2, status)

    response = http.post("/api/v1/videos/recompute-landmarks", json={"video_ids": [1, 2]})

    assert response.status_code == 409
    assert "v2" in response.json()["detail"]
    # All or none: video 1 was not queued either.
    assert count(sync_db, "landmark_jobs") == 1
    assert queued == []


@db_required
@pytest.mark.parametrize("status", ["done", "error"])
def test_recompute_again_after_the_last_one_finished(sync_db, client, queued, status):
    http, _ = client
    seed_videos(sync_db, 1)
    insert_job(sync_db, 1, status)

    response = http.post("/api/v1/videos/recompute-landmarks", json={"video_ids": [1]})

    assert response.status_code == 202
    assert http.get("/api/v1/videos/1").json()["landmarks_job"]["status"] == "in_queue"


@db_required
def test_recompute_of_a_missing_video_queues_nothing(sync_db, client, queued):
    http, _ = client
    seed_videos(sync_db, 1)

    response = http.post("/api/v1/videos/recompute-landmarks", json={"video_ids": [1, 99]})

    assert response.status_code == 404
    assert count(sync_db, "landmark_jobs") == 0
    assert queued == []


@db_required
def test_recompute_of_a_dataset_queues_its_videos_except_those_already_recomputing(
    sync_db, client, queued
):
    http, _ = client
    seed_videos(sync_db, 4)
    with sync_db.begin() as conn:
        conn.execute(text("INSERT INTO datasets (name, description) VALUES ('D', '')"))
        conn.execute(text("UPDATE videos SET dataset_id = 1 WHERE id IN (1, 2, 3)"))
    insert_job(sync_db, 2, "processing")

    response = http.post("/api/v1/datasets/1/recompute-landmarks")

    assert response.status_code == 202
    jobs = response.json()
    # Video 2 is still being recomputed and video 4 is in no dataset.
    assert [job["video_id"] for job in jobs] == [1, 3]
    assert queued == [job["id"] for job in jobs]

    again = http.post("/api/v1/datasets/1/recompute-landmarks")
    assert again.status_code == 202
    assert again.json() == []
    assert http.post("/api/v1/datasets/99/recompute-landmarks").status_code == 404


@db_required
def test_database_allows_one_active_job_per_video(sync_db):
    seed_videos(sync_db, 1)
    insert_job(sync_db, 1, "in_queue")
    insert_job(sync_db, 1, "error")

    with pytest.raises(IntegrityError):
        insert_job(sync_db, 1, "processing")


@db_required
def test_deleting_a_video_deletes_its_jobs(sync_db, client):
    http, _ = client
    seed_videos(sync_db, 1)
    insert_job(sync_db, 1, "processing")

    assert http.delete("/api/v1/videos/1").status_code == 204
    assert count(sync_db, "landmark_jobs") == 0


# --- the Celery task, run eagerly with a fake S3 and MediaPipe -------------------------------


@pytest.fixture
def worker(monkeypatch, tmp_path, sync_db):
    state = SimpleNamespace(uploaded=[], deleted=[], frames=62, timing=(0.0, 2.0), on_extract=None)

    class FakeS3:
        def download(self, key, path):
            with open(path, "wb") as file:
                file.write(b"v" * VIDEO_BYTES)

        def upload(self, path, key):
            state.uploaded.append(key)

        def delete(self, key):
            state.deleted.append(key)

    class FakeLandmarks:
        def extract_from_video(self, path):
            if state.on_extract:
                state.on_extract()
            return np.zeros((state.frames, 225), dtype=np.float32)

        def read_timing(self, path):
            return state.timing

    engine = create_async_engine(DATABASE_URL.replace("+psycopg2", "+asyncpg"), poolclass=NullPool)
    monkeypatch.setattr(
        tasks, "AsyncSessionLocal",
        async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False),
    )
    monkeypatch.setattr(tasks, "S3Service", FakeS3)
    monkeypatch.setattr(tasks, "LandmarkExtractionService", FakeLandmarks)
    monkeypatch.setattr(tasks.config, "tmp_dir", str(tmp_path))
    monkeypatch.setattr(tasks.secrets, "token_hex", lambda nbytes: "t")
    yield state
    tasks.run_async(engine.dispose())


VIDEO_BYTES = 1000


def read_one(engine, sql):
    with engine.connect() as conn:
        return conn.execute(text(sql)).one()


@db_required
def test_task_swaps_landmarks_and_moves_clips_to_the_new_rate(sync_db, worker):
    # An old browser recording: read at 1000 fps with duplicated frames, a clip at 0.5 s .. 1.0 s.
    video_id = seed(sync_db, clips=0)
    with sync_db.begin() as conn:
        conn.execute(text("UPDATE videos SET fps = 1000, total_length_seconds = 2.0"))
        conn.execute(text(
            "INSERT INTO clips (start_frame_index, end_frame_index, video_id, gesture_class_id, gesture_type_id) "
            "VALUES (500, 999, :v, 1, 1)"), {"v": video_id})
    insert_job(sync_db, video_id, "in_queue")

    result = tasks.recompute_landmarks.apply(args=(1,))

    assert result.successful()
    assert read_one(sync_db, "SELECT fps, total_length_seconds FROM videos") == (31, 2.0)
    assert read_one(sync_db, "SELECT filepath, landmark_on_video_preview_path FROM landmarks") == (
        "a_t_landmarks.npy", None
    )
    # The recomputation measures both files: 62 rows x 225 float32 plus the 128-byte .npy header.
    assert read_one(sync_db, "SELECT size_bytes FROM videos") == (VIDEO_BYTES,)
    assert read_one(sync_db, "SELECT size_bytes FROM landmarks") == (62 * 225 * 4 + 128,)
    assert read_one(sync_db, "SELECT start_frame_index, end_frame_index FROM clips") == (15, 30)
    assert read_one(sync_db, "SELECT status FROM landmark_jobs") == ("done",)
    assert worker.uploaded == ["a_t_landmarks.npy"]
    assert worker.deleted == ["landmarks/a.npy", "previews/a.mp4"]


@db_required
def test_task_keeps_an_old_file_another_video_uses(sync_db, worker):
    video_id = seed(sync_db, clips=0)
    with sync_db.begin() as conn:
        other = conn.execute(text(
            "INSERT INTO videos (name, filepath) VALUES ('b', 'videos/a.mp4') RETURNING id")).scalar_one()
        conn.execute(text("INSERT INTO landmarks (filepath, video_id) VALUES ('landmarks/a.npy', :v)"),
                     {"v": other})
    insert_job(sync_db, video_id, "in_queue")

    tasks.recompute_landmarks.apply(args=(1,))

    assert worker.deleted == ["previews/a.mp4"]


@db_required
def test_video_deleted_during_recompute_removes_the_new_file(sync_db, worker):
    video_id = seed(sync_db, clips=0)
    insert_job(sync_db, video_id, "in_queue")

    def delete_video():
        with sync_db.begin() as conn:
            conn.execute(text("DELETE FROM videos"))

    worker.on_extract = delete_video

    result = tasks.recompute_landmarks.apply(args=(1,))

    assert result.failed()
    assert worker.deleted == ["a_t_landmarks.npy"]
    assert count(sync_db, "landmark_jobs") == 0


@pytest.fixture
def remux(monkeypatch, worker):
    """A browser recording without a stored duration: the remux gives it one."""
    worker.timing = (7.5, 0.0)
    remuxed = []

    def fake_make_seekable(path):
        remuxed.append(path)
        worker.timing = (7.5, 2.0)
        return True

    monkeypatch.setattr(tasks, "make_seekable", fake_make_seekable)
    return remuxed


@db_required
def test_task_rewrites_a_recording_without_duration_under_the_same_key(sync_db, worker, remux):
    video_id = seed(sync_db, clips=0, video_filepath="videos/a.webm")
    insert_job(sync_db, video_id, "in_queue")

    result = tasks.recompute_landmarks.apply(args=(1,))

    assert result.successful()
    assert len(remux) == 1
    assert worker.uploaded == ["videos/a.webm", "a_t_landmarks.npy"]
    assert read_one(sync_db, "SELECT filepath FROM videos") == ("videos/a.webm",)
    assert read_one(sync_db, "SELECT fps FROM videos") == (7.5,)


@db_required
def test_rewritten_recording_of_a_video_deleted_meanwhile_is_removed(sync_db, worker, remux):
    video_id = seed(sync_db, clips=0, video_filepath="videos/a.webm")
    insert_job(sync_db, video_id, "in_queue")

    def delete_video():
        with sync_db.begin() as conn:
            conn.execute(text("DELETE FROM videos"))

    worker.on_extract = delete_video

    assert tasks.recompute_landmarks.apply(args=(1,)).failed()
    assert worker.deleted == ["a_t_landmarks.npy", "videos/a.webm"]


@db_required
def test_task_leaves_a_video_with_a_duration_alone(sync_db, worker, remux):
    worker.timing = (30.0, 2.0)
    video_id = seed(sync_db, clips=0, video_filepath="videos/a.webm")
    insert_job(sync_db, video_id, "in_queue")

    tasks.recompute_landmarks.apply(args=(1,))

    assert remux == []
    assert worker.uploaded == ["a_t_landmarks.npy"]
