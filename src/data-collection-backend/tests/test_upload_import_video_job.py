from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from app.dependencies import get_db, get_s3
from app.main import app
from app.models.import_video_job import ImportVideoJobStatusEnum
from app.schemas.import_video_job import ImportVideoJobSchema
from app.services.video import VideoService


class FakeS3:
    def __init__(self):
        self.uploads = []

    def upload_bytes(self, data, s3_key, content_type):
        self.uploads.append((data, s3_key, content_type))


@pytest.fixture
def client(monkeypatch):
    s3 = FakeS3()
    created = []

    async def fake_db():
        yield None

    async def fake_create(self, name, filepath, description, dataset_id, **clip_fields):
        created.append(dict(name=name, filepath=filepath, description=description, dataset_id=dataset_id, **clip_fields))
        now = datetime.now(timezone.utc)
        return ImportVideoJobSchema(
            id=1,
            status=ImportVideoJobStatusEnum.in_queue,
            created_at=now,
            updated_at=now,
            video_name=name,
            video_filepath=filepath,
            video_description=description,
            dataset_id=dataset_id,
            error_message=None,
            video_id=None,
            **clip_fields,
        )

    monkeypatch.setattr(VideoService, "__init__", lambda self, db: None)
    monkeypatch.setattr(VideoService, "create_video_import_job", fake_create)
    app.dependency_overrides[get_db] = fake_db
    app.dependency_overrides[get_s3] = lambda: s3
    try:
        yield TestClient(app), s3, created
    finally:
        app.dependency_overrides.clear()


def test_upload_stores_video_and_creates_job_with_clip(client):
    http, s3, created = client
    response = http.post(
        "/api/v1/import-video-jobs/upload",
        data={
            "video_name": "T1 take",
            "dataset_id": "3",
            "gesture_class_id": "1",
            "gesture_type_id": "2",
            "clip_start_seconds": "0.5",
            "clip_end_seconds": "2.5",
            "duration_seconds": "3.0",
        },
        files={"video": ("my recording.webm", b"fake-video", "video/webm;codecs=vp9")},
    )

    assert response.status_code == 200, response.text
    [(data, key, content_type)] = s3.uploads
    assert data == b"fake-video"
    assert key.startswith("videos/dataset-3/") and key.endswith("_my-recording.webm")
    assert content_type == "video/webm"

    [job] = created
    assert job["filepath"] == key
    assert job["dataset_id"] == 3
    assert job["gesture_class_id"] == 1 and job["gesture_type_id"] == 2
    assert job["clip_start_seconds"] == 0.5 and job["clip_end_seconds"] == 2.5
    assert job["duration_seconds"] == 3.0
    assert response.json()["video_filepath"] == key


def test_upload_rejects_non_video(client):
    http, s3, created = client
    response = http.post(
        "/api/v1/import-video-jobs/upload",
        data={"video_name": "x"},
        files={"video": ("notes.txt", b"hello", "text/plain")},
    )
    assert response.status_code == 415
    assert not s3.uploads and not created


def test_upload_validates_clip_fields(client):
    http, s3, created = client
    response = http.post(
        "/api/v1/import-video-jobs/upload",
        data={"video_name": "x", "gesture_class_id": "1"},
        files={"video": ("a.webm", b"v", "video/webm")},
    )
    assert response.status_code == 422
    assert not s3.uploads and not created
