"""The import task checks that the target dataset still exists and cleans up its files on failure.

A successful import keeps only the normalized copy of the uploaded video.
"""
from types import SimpleNamespace

import numpy as np
import pytest

from app.models.import_video_job import ImportVideoJobStatusEnum
from app.services.landmark_extraction import ExtractedLandmarks
from app.workers import tasks

# Uploads get a random token in the key; fixed to "t" by the fixture.
SOURCE_KEY = "videos/a.mp4"
VIDEO_KEY = "videos/a_t.mp4"
NPY_KEY = "a_t_landmarks.npy"
TIMESTAMPS_KEY = "a_t_timestamps.npy"
UPLOADS = [VIDEO_KEY, NPY_KEY, TIMESTAMPS_KEY]


class FakeS3:
    def __init__(self):
        self.uploaded = []
        self.deleted = []

    def download(self, key, path):
        with open(path, "wb") as file:
            file.write(b"video")

    def upload(self, path, key, content_type=None):
        self.uploaded.append(key)

    def delete(self, key):
        self.deleted.append(key)


class FakeSession:
    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def commit(self):
        pass

    async def rollback(self):
        pass


@pytest.fixture
def worker(monkeypatch, tmp_path):
    """Runs process_video with fakes; `dataset_exists` answers the dataset checks in order."""
    state = SimpleNamespace(
        s3=FakeS3(), statuses=[], dataset_exists=[], used_keys=set(), keys_of_other_jobs=set(),
        videos_created=0, extraction_errors=[], video_authors=[],
    )

    class FakeLandmarks:
        def extract_from_video(self, path):
            if state.extraction_errors:
                raise state.extraction_errors.pop(0)
            return ExtractedLandmarks(np.zeros((10, 225), dtype=np.float32), np.arange(10) / 30, 0.33)

    def fake_normalize(source_path, target_path):
        assert source_path != target_path  # ffmpeg cannot write over its input
        with open(target_path, "wb") as file:
            file.write(b"mp4")

    class FakeImportJobCrud:
        def __init__(self, session):
            pass

        async def read(self, job_id):
            return SimpleNamespace(
                video_filepath=SOURCE_KEY, dataset_id=7, duration_seconds=None,
                video_name="a", video_description="", gesture_class_id=None, gesture_type_id=None,
                created_by_id=5,
            )

        async def update_status(self, *args, **kwargs):
            pass

        async def is_file_used_by_other_jobs(self, key, job_id):
            return key in state.keys_of_other_jobs

    class FakeDatasetCrud:
        def __init__(self, session):
            pass

        async def read(self, dataset_id):
            return SimpleNamespace(id=dataset_id) if state.dataset_exists.pop(0) else None

    class FakeVideoCrud:
        def __init__(self, session):
            pass

        async def create(self, *args, **kwargs):
            state.videos_created += 1
            state.video_authors.append(kwargs.get("created_by_id"))
            return SimpleNamespace(id=1)

        async def add_landmark(self, *args, **kwargs):
            pass

        async def unused_files(self, keys):
            return [key for key in keys if key not in state.used_keys]

    monkeypatch.setattr(tasks, "S3Service", lambda: state.s3)
    monkeypatch.setattr(tasks, "LandmarkExtractionService", FakeLandmarks)
    monkeypatch.setattr(tasks, "normalize_video", fake_normalize)
    monkeypatch.setattr(tasks, "AsyncSessionLocal", FakeSession)
    monkeypatch.setattr(tasks, "ImportVideoJobCrud", FakeImportJobCrud)
    monkeypatch.setattr(tasks, "DatasetCrud", FakeDatasetCrud)
    monkeypatch.setattr(tasks, "VideoCrud", FakeVideoCrud)
    monkeypatch.setattr(tasks.config, "tmp_dir", str(tmp_path))
    monkeypatch.setattr(tasks.secrets, "token_hex", lambda nbytes: "t")
    monkeypatch.setattr(
        tasks, "set_import_job_status",
        lambda job_id, status, error_message=None: state.statuses.append((status, error_message)),
    )
    return state


def test_import_into_deleted_dataset_fails_before_extraction(worker):
    worker.dataset_exists = [False]

    result = tasks.process_video.apply(args=(1,))

    assert result.failed()
    assert worker.s3.uploaded == []
    # The source video will never belong to a video record, so it is removed.
    assert worker.s3.deleted == [SOURCE_KEY]
    assert worker.statuses[-1] == (ImportVideoJobStatusEnum.error, "Dataset 7 was deleted")


def test_dataset_deleted_during_import_rolls_back_upload(worker):
    worker.dataset_exists = [True, False]

    result = tasks.process_video.apply(args=(1,))

    assert result.failed()
    assert worker.s3.uploaded == UPLOADS
    assert worker.s3.deleted == UPLOADS + [SOURCE_KEY]
    assert worker.videos_created == 0
    assert worker.statuses[-1] == (ImportVideoJobStatusEnum.error, "Dataset 7 was deleted")


def test_cleanup_keeps_files_other_records_use(worker):
    worker.dataset_exists = [True, False]
    worker.used_keys = {*UPLOADS, SOURCE_KEY}

    tasks.process_video.apply(args=(1,))

    assert worker.s3.deleted == []


def test_cleanup_keeps_source_another_import_needs(worker):
    worker.dataset_exists = [False]
    worker.keys_of_other_jobs = {SOURCE_KEY}

    tasks.process_video.apply(args=(1,))

    assert worker.s3.deleted == []


def test_transient_failure_keeps_source_for_the_retry(worker):
    worker.dataset_exists = [True, True, True]
    worker.extraction_errors = [OSError("mediapipe hiccup")]

    result = tasks.process_video.apply(args=(1,))

    assert result.successful()
    assert worker.s3.deleted == [SOURCE_KEY]
    assert worker.videos_created == 1


def test_last_failed_retry_removes_source(worker):
    worker.dataset_exists = [True] * 4
    worker.extraction_errors = [OSError("mediapipe hiccup")] * 4

    result = tasks.process_video.apply(args=(1,))

    assert result.failed()
    assert worker.s3.deleted == [SOURCE_KEY]
    assert worker.statuses[-1][0] == ImportVideoJobStatusEnum.error


def test_successful_import_keeps_only_the_normalized_copy(worker):
    worker.dataset_exists = [True, True]

    result = tasks.process_video.apply(args=(1,))

    assert result.successful()
    assert worker.s3.uploaded == UPLOADS
    assert worker.s3.deleted == [SOURCE_KEY]
    assert worker.videos_created == 1
    # The author of the import becomes the author of the video.
    assert worker.video_authors == [5]


def test_successful_import_keeps_upload_another_import_needs(worker):
    worker.dataset_exists = [True, True]
    worker.keys_of_other_jobs = {SOURCE_KEY}

    assert tasks.process_video.apply(args=(1,)).successful()
    assert worker.s3.deleted == []
