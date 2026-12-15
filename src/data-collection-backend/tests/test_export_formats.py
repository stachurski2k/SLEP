"""The export worker's zip in both formats, against a real Postgres (see test_entity_deletes)."""
import io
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

    def run(format_):
        with sync_db.begin() as conn:
            job_id = conn.execute(text(
                "INSERT INTO export_dataset_jobs (original_dataset_id, status, format, created_at, updated_at) "
                "VALUES (1, 'in_queue', :format, now(), now()) RETURNING id"
            ), {"format": format_}).scalar_one()
        key = tasks.export_dataset_task.run(job_id)
        return key, zipfile.ZipFile(io.BytesIO(uploads[key]))

    yield run
    tasks.run_async(engine.dispose())


def load(archive, name):
    return np.load(io.BytesIO(archive.read(name)))


@db_required
def test_raw_export_keeps_the_stored_layout(exported, sync_db):
    key, archive = exported("raw")

    assert key.endswith("_raw.zip")
    assert sorted(archive.namelist()) == ["CAT/1_2.npy", "DOG/1_1.npy"]
    assert load(archive, "DOG/1_1.npy").shape == (4, 225)
    with sync_db.connect() as conn:
        size = conn.execute(text("SELECT size_bytes FROM exported_datasets")).scalar_one()
    assert size == archive.fp.getbuffer().nbytes


@db_required
def test_raw_export_adds_the_frame_times_of_each_clip(exported, sync_db):
    with sync_db.begin() as conn:
        conn.execute(text("UPDATE landmarks SET timestamps_filepath = 'v_timestamps.npy'"))

    _, archive = exported("raw")

    assert sorted(archive.namelist()) == [
        "CAT/1_2.npy", "CAT/1_2_timestamps.npy", "DOG/1_1.npy", "DOG/1_1_timestamps.npy",
    ]
    assert load(archive, "CAT/1_2_timestamps.npy").tolist() == [0.9, 1.0, 1.1, 1.2, 1.3]


@db_required
def test_raw_export_places_older_landmarks_by_fps(exported, sync_db):
    with sync_db.begin() as conn:
        conn.execute(text("UPDATE videos SET fps = 10"))

    _, archive = exported("raw")

    assert load(archive, "DOG/1_1_timestamps.npy").tolist() == [0.0, 0.1, 0.2, 0.3]


@db_required
def test_training_export_is_ready_for_the_training(exported):
    key, archive = exported("training")

    assert key.endswith("_training.zip")
    assert sorted(archive.namelist()) == ["Features/CAT/1_2.npy", "Features/DOG/1_1.npy"]
    features = load(archive, "Features/CAT/1_2.npy")
    assert features.shape == (5, 144) and features.dtype == np.float32
    assert not np.isnan(features[:, :81]).any()
    assert np.isnan(features[:, 81:]).all()
