"""Recomputing the landmarks of existing videos against a real Postgres (see test_entity_deletes)."""
from types import SimpleNamespace

import numpy as np
import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.services import video as video_service
from app.services.landmark_extraction import ExtractedLandmarks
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


# --- the Celery task, run eagerly with a fake S3, ffmpeg and MediaPipe ---------------------


@pytest.fixture
def worker(monkeypatch, tmp_path, sync_db):
    state = SimpleNamespace(
        uploaded=[], deleted=[], normalized=[], timestamps=np.arange(62) / 31, old_timestamps=None,
        on_extract=None,
    )

    class FakeS3:
        def download(self, key, path):
            if key.endswith("_timestamps.npy"):
                np.save(path, state.old_timestamps)
                return
            with open(path, "wb") as file:
                file.write(b"v" * VIDEO_BYTES)

        def upload(self, path, key, content_type=None):
            state.uploaded.append(key)

        def delete(self, key):
            state.deleted.append(key)

    class FakeLandmarks:
        def extract_from_video(self, path):
            if state.on_extract:
                state.on_extract()
            frames = len(state.timestamps)
            return ExtractedLandmarks(np.zeros((frames, 225), dtype=np.float32), state.timestamps, 2.0)

    def fake_normalize(source_path, target_path):
        assert source_path != target_path  # ffmpeg cannot write over its input
        state.normalized.append(source_path)
        with open(target_path, "wb") as file:
            file.write(b"n" * NORMALIZED_BYTES)

    engine = create_async_engine(DATABASE_URL.replace("+psycopg2", "+asyncpg"), poolclass=NullPool)
    monkeypatch.setattr(
        tasks, "AsyncSessionLocal",
        async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False),
    )
    monkeypatch.setattr(tasks, "S3Service", FakeS3)
    monkeypatch.setattr(tasks, "LandmarkExtractionService", FakeLandmarks)
    monkeypatch.setattr(tasks, "normalize_video", fake_normalize)
    monkeypatch.setattr(tasks.config, "tmp_dir", str(tmp_path))
    monkeypatch.setattr(tasks.secrets, "token_hex", lambda nbytes: "t")
    yield state
    tasks.run_async(engine.dispose())


VIDEO_BYTES = 1000
NORMALIZED_BYTES = 600
UPLOADS = ["videos/a_t.mp4", "a_t_landmarks.npy", "a_t_timestamps.npy"]


def read_one(engine, sql):
    with engine.connect() as conn:
        return conn.execute(text(sql)).one()


def add_clip(engine, video_id, start, end):
    with engine.begin() as conn:
        conn.execute(text(
            "INSERT INTO clips (start_frame_index, end_frame_index, video_id, gesture_class_id, gesture_type_id) "
            "VALUES (:s, :e, :v, 1, 1)"), {"s": start, "e": end, "v": video_id})


@db_required
def test_task_normalizes_the_video_swaps_landmarks_and_moves_clips(sync_db, worker):
    # An old browser recording: read at 1000 fps with duplicated frames, a clip at 0.5 s .. 1.0 s.
    video_id = seed(sync_db, clips=0)
    with sync_db.begin() as conn:
        conn.execute(text("UPDATE videos SET fps = 1000, total_length_seconds = 2.0"))
    add_clip(sync_db, video_id, 500, 999)
    insert_job(sync_db, video_id, "in_queue")

    result = tasks.recompute_landmarks.apply(args=(1,))

    assert result.successful()
    assert worker.normalized != []
    assert read_one(sync_db, "SELECT filepath, normalized, fps, total_length_seconds FROM videos") == (
        "videos/a_t.mp4", True, 31, 2.0
    )
    assert read_one(
        sync_db, "SELECT filepath, timestamps_filepath, landmark_on_video_preview_path FROM landmarks"
    ) == ("a_t_landmarks.npy", "a_t_timestamps.npy", None)
    # The normalized video, and both landmark files: 62 rows x 225 float32 and 62 float64 frame
    # times, each with a 128-byte .npy header.
    assert read_one(sync_db, "SELECT size_bytes FROM videos") == (NORMALIZED_BYTES,)
    assert read_one(sync_db, "SELECT size_bytes FROM landmarks") == (62 * 225 * 4 + 128 + 62 * 8 + 128,)
    # The frames shown at 0.5 s and at 0.999 s of the 31 fps video.
    assert read_one(sync_db, "SELECT start_frame_index, end_frame_index FROM clips") == (15, 30)
    assert read_one(sync_db, "SELECT status FROM landmark_jobs") == ("done",)
    assert worker.uploaded == UPLOADS
    # The replaced landmark files and the source video.
    assert worker.deleted == ["landmarks/a.npy", "previews/a.mp4", "videos/a.mp4"]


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
def test_video_deleted_during_recompute_removes_the_new_files(sync_db, worker):
    video_id = seed(sync_db, clips=0)
    insert_job(sync_db, video_id, "in_queue")

    def delete_video():
        with sync_db.begin() as conn:
            conn.execute(text("DELETE FROM videos"))

    worker.on_extract = delete_video

    result = tasks.recompute_landmarks.apply(args=(1,))

    assert result.failed()
    assert worker.deleted == UPLOADS
    assert count(sync_db, "landmark_jobs") == 0


@db_required
def test_normalized_video_is_not_converted_again(sync_db, worker):
    video_id = seed(sync_db, clips=0, video_filepath="videos/a_x.mp4")
    with sync_db.begin() as conn:
        conn.execute(text("UPDATE videos SET normalized = true"))
    insert_job(sync_db, video_id, "in_queue")

    assert tasks.recompute_landmarks.apply(args=(1,)).successful()

    assert worker.normalized == []
    assert worker.uploaded == ["a_x_t_landmarks.npy", "a_x_t_timestamps.npy"]
    assert read_one(sync_db, "SELECT filepath, size_bytes FROM videos") == ("videos/a_x.mp4", VIDEO_BYTES)
    assert "videos/a_x.mp4" not in worker.deleted


@db_required
def test_clips_follow_the_stored_frame_times(sync_db, worker):
    # Frames 0-9 at 30 fps, then a gap (dropped frames): frame 10 at 0.5 s.
    times = np.concatenate([np.arange(10) / 30, 0.5 + np.arange(20) / 30])
    worker.old_timestamps = times
    worker.timestamps = times
    video_id = seed(sync_db, clips=0)
    with sync_db.begin() as conn:
        conn.execute(text(
            "UPDATE videos SET normalized = true, fps = 30; "
            "UPDATE landmarks SET timestamps_filepath = 'a_old_timestamps.npy'"))
    add_clip(sync_db, video_id, 10, 19)
    insert_job(sync_db, video_id, "in_queue")

    assert tasks.recompute_landmarks.apply(args=(1,)).successful()

    # The same frames: by i / fps they would have moved to frames 15..24.
    assert read_one(sync_db, "SELECT start_frame_index, end_frame_index FROM clips") == (10, 19)
    assert "a_old_timestamps.npy" in worker.deleted
