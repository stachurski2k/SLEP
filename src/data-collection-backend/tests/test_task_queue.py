import asyncio
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from botocore.exceptions import ClientError
from sqlalchemy.exc import IntegrityError

from app.dependencies import get_db
from app.main import app
from app.services.task_queue import TaskQueueError, commit_and_enqueue
from app.services.video import VideoService
from app.workers.tasks import PermanentTaskError, retry_or_fail, run_async


class FakeDb:
    def __init__(self, calls):
        self.calls = calls

    async def commit(self):
        self.calls.append("commit")


class FakeTask:
    name = "fake_task"

    def __init__(self, calls, fail=False):
        self.calls = calls
        self.fail = fail

    def delay(self, job_id):
        if self.fail:
            raise ConnectionError("redis down")
        self.calls.append(f"delay {job_id}")


def test_job_is_committed_before_task_is_published():
    calls = []

    async def mark_failed(message):
        calls.append("mark_failed")

    asyncio.run(commit_and_enqueue(FakeDb(calls), FakeTask(calls), 7, mark_failed))

    assert calls == ["commit", "delay 7"]


def test_publish_failure_marks_job_failed_and_raises():
    calls = []

    async def mark_failed(message):
        calls.append(f"mark_failed: {message}")

    with pytest.raises(TaskQueueError):
        asyncio.run(commit_and_enqueue(FakeDb(calls), FakeTask(calls, fail=True), 7, mark_failed))

    assert calls == ["commit", "mark_failed: Could not queue the task: redis down", "commit"]


def test_api_returns_503_when_queue_is_unavailable(monkeypatch):
    async def fake_db():
        yield None

    async def failing_create(self, *args, **kwargs):
        raise TaskQueueError("Could not queue the task for job 1")

    monkeypatch.setattr(VideoService, "__init__", lambda self, db: None)
    monkeypatch.setattr(VideoService, "create_video_import_job", failing_create)
    app.dependency_overrides[get_db] = fake_db
    try:
        response = TestClient(app).post(
            "/api/v1/import-video-jobs/",
            json={"video_name": "a", "video_filepath": "videos/a.mp4", "video_description": ""},
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 503


class Retry(Exception):
    pass


def make_task(retries, max_retries=3):
    task = SimpleNamespace(request=SimpleNamespace(retries=retries, id="task-1"), max_retries=max_retries)
    task.retry = lambda exc, countdown: Retry(str(exc))
    return task


def run_retry_or_fail(task, exc):
    statuses = []
    with pytest.raises(Exception) as raised:
        retry_or_fail(task, exc, lambda status, message: statuses.append((status, message)), "in_queue", "error")
    return raised.value, statuses


def test_transient_failure_requeues_job_and_retries():
    raised, statuses = run_retry_or_fail(make_task(retries=0), OSError("s3 timeout"))

    assert isinstance(raised, Retry)
    assert statuses == [("in_queue", "Attempt 1 failed, retrying: s3 timeout")]


def test_last_attempt_marks_job_as_error():
    exc = OSError("s3 timeout")
    raised, statuses = run_retry_or_fail(make_task(retries=3), exc)

    assert raised is exc
    assert statuses == [("error", "s3 timeout")]


@pytest.mark.parametrize(
    "exc",
    [
        PermanentTaskError("Video contains no frames"),
        IntegrityError("INSERT", {}, Exception("fk")),
        ClientError({"Error": {"Code": "404", "Message": "Not Found"}}, "HeadObject"),
    ],
)
def test_permanent_failure_is_not_retried(exc):
    raised, statuses = run_retry_or_fail(make_task(retries=0), exc)

    assert raised is exc
    assert [status for status, _ in statuses] == ["error"]


def test_other_s3_errors_are_retried():
    exc = ClientError({"Error": {"Code": "SlowDown", "Message": "busy"}}, "GetObject")
    raised, statuses = run_retry_or_fail(make_task(retries=1), exc)

    assert isinstance(raised, Retry)
    assert statuses[0][0] == "in_queue"


def test_run_async_reuses_one_event_loop():
    async def current_loop():
        return asyncio.get_running_loop()

    assert run_async(current_loop()) is run_async(current_loop())
