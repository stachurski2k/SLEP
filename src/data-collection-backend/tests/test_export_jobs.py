import asyncio
from types import SimpleNamespace

import pytest

from app.models.export_dataset_job import ExportDatasetJobStatusEnum
from app.workers.tasks import class_folder_name
from app.services.export_dataset import (
    ExportDatasetService,
    ExportJobConflictError,
    ExportJobNotFoundError,
)


class FakeDb:
    def __init__(self, calls):
        self.calls = calls

    async def commit(self):
        self.calls.append("commit")


class FakeJobCrud:
    def __init__(self, calls, job):
        self.calls = calls
        self.job = job

    async def read(self, job_id):
        return self.job

    async def delete(self, job_id):
        self.calls.append(f"delete job {job_id}")
        return True


class FakeExportedCrud:
    def __init__(self, calls):
        self.calls = calls

    async def read(self, exported_id):
        return SimpleNamespace(id=exported_id, filepath="exports/dataset_1_export_7.zip")

    async def delete(self, exported_id):
        self.calls.append(f"delete exported {exported_id}")
        return True


class FakeS3:
    def __init__(self, calls, fail_delete=False):
        self.calls = calls
        self.fail_delete = fail_delete

    def get_download_url(self, s3_key, expires_in=3600, filename=None):
        return f"https://s3/{s3_key}?as={filename}"

    def delete(self, s3_key):
        if self.fail_delete:
            raise ConnectionError("s3 down")
        self.calls.append(f"delete s3 {s3_key}")


def make_service(calls, status, exported_dataset_id=None):
    job = None
    if status is not None:
        job = SimpleNamespace(id=7, status=status, exported_dataset_id=exported_dataset_id)
    service = ExportDatasetService.__new__(ExportDatasetService)
    service.db = FakeDb(calls)
    service.crud = FakeJobCrud(calls, job)
    service.exported_crud = FakeExportedCrud(calls)
    return service


def test_download_url_points_to_the_zip_with_its_file_name():
    service = make_service([], ExportDatasetJobStatusEnum.done, exported_dataset_id=3)

    url = asyncio.run(service.get_download_url(7, FakeS3([])))

    assert url == "https://s3/exports/dataset_1_export_7.zip?as=dataset_1_export_7.zip"


@pytest.mark.parametrize(
    "status",
    [ExportDatasetJobStatusEnum.in_queue, ExportDatasetJobStatusEnum.processing, ExportDatasetJobStatusEnum.error],
)
def test_download_url_requires_a_finished_export(status):
    service = make_service([], status)

    with pytest.raises(ExportJobConflictError):
        asyncio.run(service.get_download_url(7, FakeS3([])))


def test_missing_job_is_not_found():
    service = make_service([], None)

    with pytest.raises(ExportJobNotFoundError):
        asyncio.run(service.get_download_url(7, FakeS3([])))
    with pytest.raises(ExportJobNotFoundError):
        asyncio.run(service.delete_export_job(7, FakeS3([])))


def test_delete_removes_records_then_the_file():
    calls = []
    service = make_service(calls, ExportDatasetJobStatusEnum.done, exported_dataset_id=3)

    asyncio.run(service.delete_export_job(7, FakeS3(calls)))

    assert calls == [
        "delete exported 3",
        "delete job 7",
        "commit",
        "delete s3 exports/dataset_1_export_7.zip",
    ]


def test_delete_succeeds_when_file_removal_fails():
    calls = []
    service = make_service(calls, ExportDatasetJobStatusEnum.done, exported_dataset_id=3)

    asyncio.run(service.delete_export_job(7, FakeS3(calls, fail_delete=True)))

    assert calls == ["delete exported 3", "delete job 7", "commit"]


def test_failed_job_is_deleted_without_touching_s3():
    calls = []
    service = make_service(calls, ExportDatasetJobStatusEnum.error)

    asyncio.run(service.delete_export_job(7, FakeS3(calls)))

    assert calls == ["delete job 7", "commit"]


def test_job_being_processed_cannot_be_deleted():
    calls = []
    service = make_service(calls, ExportDatasetJobStatusEnum.processing)

    with pytest.raises(ExportJobConflictError):
        asyncio.run(service.delete_export_job(7, FakeS3(calls)))
    assert calls == []


@pytest.mark.parametrize(
    ("name", "folder"),
    [
        ("CAT", "CAT"),
        ("dzień dobry", "dzień dobry"),
        ("a/b\\c:d", "a_b_c_d"),
        ("..", "class_5"),
        ("   ", "class_5"),
    ],
)
def test_class_folder_name_is_a_safe_path_segment(name, folder):
    assert class_folder_name(SimpleNamespace(id=5, name=name)) == folder
