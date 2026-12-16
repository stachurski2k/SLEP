"""Importing a dataset from a zip archive, and unique dataset names, against a real Postgres
(see tests/test_entity_deletes.py for how to start one)."""
import io
import zipfile
from types import SimpleNamespace

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.services import dataset as dataset_service
from app.services.dataset_archive import read_archive
from app.workers import tasks
from tests.test_entity_deletes import DATABASE_URL, client, count, db_required, sync_db  # noqa: F401


def rows(engine, query):
    with engine.connect() as conn:
        return [tuple(row) for row in conn.execute(text(query)).all()]


# --- unique dataset names -------------------------------------------------------------------

@db_required
def test_dataset_names_are_unique_ignoring_case_and_spaces(sync_db, client):
    http, _ = client
    assert http.post("/api/v1/datasets/", json={"name": "Alfabet", "description": ""}).status_code == 200

    response = http.post("/api/v1/datasets/", json={"name": " alfabet ", "description": ""})

    assert response.status_code == 409
    assert count(sync_db, "datasets") == 1


@db_required
def test_renaming_to_a_taken_name_is_refused(sync_db, client):
    http, _ = client
    http.post("/api/v1/datasets/", json={"name": "A", "description": ""})
    second = http.post("/api/v1/datasets/", json={"name": "B", "description": ""}).json()

    assert http.patch(f"/api/v1/datasets/{second['id']}", json={"name": "a", "description": ""}).status_code == 409
    # Keeping its own name (another case) is fine.
    assert http.patch(f"/api/v1/datasets/{second['id']}", json={"name": "b", "description": "x"}).status_code == 200


# --- the import API -------------------------------------------------------------------------

@pytest.fixture
def api(client, monkeypatch):
    http, s3 = client
    s3.sizes = {"dataset-imports/x_zbior.zip": 1000, "dataset-imports/x_big.zip": 2 * 1024 ** 3}
    s3.size = lambda key: s3.sizes.get(key)
    queued = []
    monkeypatch.setattr(dataset_service.import_dataset_archive, "delay", queued.append)
    return http, s3, queued


def import_request(**fields):
    body = {
        "archive_filepath": "dataset-imports/x_zbior.zip",
        "archive_name": "zbior.zip",
        "dataset_name": "Zbiór",
    }
    return {**body, **fields}


@db_required
def test_import_queues_the_job(sync_db, api):
    http, _, queued = api

    response = http.post("/api/v1/import-dataset-jobs/", json=import_request())

    assert response.status_code == 200
    job = response.json()
    assert (job["status"], job["dataset_name"], job["videos_pending"]) == ("in_queue", "Zbiór", 0)
    assert queued == [job["id"]]
    # Its name is reserved until it is unpacked.
    assert http.post("/api/v1/datasets/", json={"name": "zbiór", "description": ""}).status_code == 409
    assert http.post("/api/v1/import-dataset-jobs/", json=import_request()).status_code == 409


@db_required
def test_import_refuses_a_taken_name(sync_db, api):
    http, _, queued = api
    http.post("/api/v1/datasets/", json={"name": "zbiór", "description": ""})

    assert http.post("/api/v1/import-dataset-jobs/", json=import_request()).status_code == 409
    assert queued == []


@db_required
@pytest.mark.parametrize(
    "key, status",
    [("videos/a.mp4", 400), ("dataset-imports/missing.zip", 400), ("dataset-imports/x_big.zip", 413)],
)
def test_import_checks_the_archive(sync_db, api, key, status):
    http, s3, queued = api

    assert http.post("/api/v1/import-dataset-jobs/", json=import_request(archive_filepath=key)).status_code == status
    assert queued == []
    assert s3.deleted == (["dataset-imports/x_big.zip"] if status == 413 else [])


# --- the worker -----------------------------------------------------------------------------

class FakeS3:
    def __init__(self, fail_on: int | None = None):
        self.uploaded = []
        self.deleted = []
        self.fail_on = fail_on

    def upload(self, path, key, content_type=None):
        if self.fail_on is not None and len(self.uploaded) == self.fail_on:
            raise RuntimeError("S3 is down")
        self.uploaded.append(key)

    def delete(self, key):
        self.deleted.append(key)


@pytest.fixture
def worker_db(sync_db, monkeypatch, tmp_path):
    engine = create_async_engine(DATABASE_URL.replace("+psycopg2", "+asyncpg"), poolclass=NullPool)
    monkeypatch.setattr(
        tasks, "AsyncSessionLocal",
        async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False),
    )
    monkeypatch.setattr(tasks.config, "tmp_dir", str(tmp_path))
    with sync_db.begin() as conn:
        conn.execute(text("INSERT INTO gesture_classes (name) VALUES ('Dom')"))
        conn.execute(text(
            "INSERT INTO import_dataset_jobs (status, created_at, updated_at, archive_filepath, "
            "archive_name, dataset_name) VALUES ('processing', now(), now(), 'dataset-imports/z.zip', "
            "'z.zip', 'Zbiór')"
        ))
    yield sync_db
    tasks.run_async(engine.dispose())


def unpack(s3, names):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name in names:
            archive.writestr(name, b"video")
    archive = zipfile.ZipFile(buffer)
    job = SimpleNamespace(id=1, dataset_name="Zbiór", dataset_description="", created_by_id=None)
    return tasks.run_async(tasks.unpack_dataset_archive(s3, job, archive, read_archive(archive)))


@db_required
def test_unpacking_creates_classes_dataset_and_video_jobs(worker_db):
    s3 = FakeS3()

    video_job_ids = unpack(s3, ["dom/a.mp4", "kot/b.webm", "Kot/c.mov"])

    assert len(video_job_ids) == 3
    # "dom" matched the existing "Dom"; "kot" and "Kot" are one new class.
    assert rows(worker_db, "SELECT id, name FROM gesture_classes ORDER BY id") == [(1, "Dom"), (2, "kot")]
    assert rows(worker_db, "SELECT name FROM gesture_types") == [("Dynamic",)]
    assert rows(worker_db, "SELECT id, name FROM datasets") == [(1, "Zbiór")]
    assert rows(
        worker_db,
        "SELECT video_name, dataset_id, gesture_class_id, gesture_type_id, clip_start_seconds, "
        "clip_end_seconds, import_dataset_job_id, status FROM import_video_jobs ORDER BY id",
    ) == [
        ("a", 1, 1, 1, None, None, 1, "in_queue"),
        ("b", 1, 2, 1, None, None, 1, "in_queue"),
        ("c", 1, 2, 1, None, None, 1, "in_queue"),
    ]
    assert all(key.startswith("videos/dataset-1/") for key in s3.uploaded)
    assert rows(
        worker_db, "SELECT status, dataset_id, video_count, created_class_count FROM import_dataset_jobs"
    ) == [("done", 1, 3, 1)]


@db_required
def test_a_failed_unpacking_leaves_nothing(worker_db):
    s3 = FakeS3(fail_on=1)

    with pytest.raises(RuntimeError):
        unpack(s3, ["dom/a.mp4", "kot/b.mp4"])

    assert s3.deleted == s3.uploaded and len(s3.uploaded) == 1
    assert (count(worker_db, "datasets"), count(worker_db, "import_video_jobs")) == (0, 0)
    assert rows(worker_db, "SELECT name FROM gesture_classes") == [("Dom",)]


@db_required
def test_unpacking_refuses_a_taken_name(worker_db):
    with worker_db.begin() as conn:
        conn.execute(text("INSERT INTO datasets (name, description) VALUES ('ZBIÓR', '')"))

    with pytest.raises(tasks.PermanentTaskError, match="already exists"):
        unpack(FakeS3(), ["dom/a.mp4"])
