"""The export worker's zip (whole recordings with their clips), against a real Postgres (see test_entity_deletes)."""
import io
import json
import zipfile

import numpy as np
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.workers import tasks
from tests.test_entity_deletes import DATABASE_URL, db_required, sync_db  # noqa: F401

# 10 frames with a gap after the fifth (dropped frames).
FRAME_TIMES = np.array([0.0, 0.1, 0.2, 0.3, 0.4, 0.9, 1.0, 1.1, 1.2, 1.3])


@pytest.fixture
def exported(monkeypatch, tmp_path, sync_db):
    """Runs export_dataset_task for a dataset with one video and two clips; returns the zip."""
    landmarks = np.full((10, 225), 0.5, dtype=np.float32)
    landmarks[:, 162:] = np.nan  # the right hand is never detected
    uploads = {}

    class FakeS3:
        def download(self, key, path):
            np.save(path, FRAME_TIMES if key.endswith("_timestamps.npy") else landmarks)

        def upload(self, path, key, content_type=None):
            with open(path, "rb") as file:
                uploads[key] = file.read()

    with sync_db.begin() as conn:
        conn.execute(text("INSERT INTO datasets (name, description) VALUES ('D', '')"))
        conn.execute(text("INSERT INTO gesture_classes (name) VALUES ('DOG'), ('CAT')"))
        conn.execute(text("INSERT INTO gesture_types (name) VALUES ('T')"))
        conn.execute(text("INSERT INTO videos (name, filepath, dataset_id) VALUES ('v', 'videos/v.mp4', 1)"))
        conn.execute(text("INSERT INTO landmarks (filepath, video_id) VALUES ('v.npy', 1)"))
        conn.execute(text(
            "INSERT INTO clips (start_frame_index, end_frame_index, video_id, gesture_class_id, gesture_type_id) "
            "VALUES (0, 3, 1, 1, 1), (5, 9, 1, 2, 1)"
        ))

    engine = create_async_engine(DATABASE_URL.replace("+psycopg2", "+asyncpg"), poolclass=NullPool)
    monkeypatch.setattr(
        tasks, "AsyncSessionLocal",
        async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False),
    )
    monkeypatch.setattr(tasks, "S3Service", FakeS3)
    monkeypatch.setattr(tasks.config, "tmp_dir", str(tmp_path))

    def run():
        with sync_db.begin() as conn:
            job_id = conn.execute(text(
                "INSERT INTO export_dataset_jobs (original_dataset_id, status, created_at, updated_at) "
                "VALUES (1, 'in_queue', now(), now()) RETURNING id"
            )).scalar_one()
        key = tasks.export_dataset_task.run(job_id)
        return key, zipfile.ZipFile(io.BytesIO(uploads[key]))

    yield run
    tasks.run_async(engine.dispose())


def load(archive, name):
    return np.load(io.BytesIO(archive.read(name)))


@db_required
def test_export_holds_the_whole_recording_and_its_clips(exported, sync_db):
    with sync_db.begin() as conn:
        conn.execute(text("UPDATE landmarks SET timestamps_filepath = 'v_timestamps.npy'"))

    key, archive = exported()

    assert key.endswith("_sequences.zip")
    assert sorted(archive.namelist()) == [
        "sequences/1/clips.json", "sequences/1/landmarks.npy", "sequences/1/timestamps.npy",
    ]
    landmarks = load(archive, "sequences/1/landmarks.npy")
    assert landmarks.shape == (10, 225) and landmarks.dtype == np.float32
    assert load(archive, "sequences/1/timestamps.npy").tolist() == FRAME_TIMES.tolist()
    info = json.loads(archive.read("sequences/1/clips.json"))
    assert info["video_id"] == 1 and info["frame_count"] == 10
    assert info["clips"] == [
        {"clip_id": 1, "gloss": "DOG", "start_frame": 0, "end_frame": 3, "start_s": 0.0, "end_s": 0.3},
        {"clip_id": 2, "gloss": "CAT", "start_frame": 5, "end_frame": 9, "start_s": 0.9, "end_s": 1.3},
    ]
    with sync_db.connect() as conn:
        size = conn.execute(text("SELECT size_bytes FROM exported_datasets")).scalar_one()
    assert size == archive.fp.getbuffer().nbytes


@db_required
def test_export_places_older_landmarks_by_fps(exported, sync_db):
    with sync_db.begin() as conn:
        conn.execute(text("UPDATE videos SET fps = 10"))

    _, archive = exported()

    assert load(archive, "sequences/1/timestamps.npy").tolist() == pytest.approx(np.arange(10) / 10)
    assert json.loads(archive.read("sequences/1/clips.json"))["clips"][1]["start_s"] == 0.5


@db_required
def test_export_without_frame_times_has_no_seconds(exported, sync_db):
    with sync_db.begin() as conn:
        conn.execute(text("UPDATE videos SET fps = 0"))
        conn.execute(text("UPDATE clips SET end_frame_index = 20 WHERE id = 2"))

    _, archive = exported()

    assert "sequences/1/timestamps.npy" not in archive.namelist()
    clips = json.loads(archive.read("sequences/1/clips.json"))["clips"]
    # A clip past the end of the landmarks is cut to the last frame.
    assert clips[1] == {"clip_id": 2, "gloss": "CAT", "start_frame": 5, "end_frame": 9,
                        "start_s": None, "end_s": None}
