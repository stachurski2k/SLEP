import logging
from collections.abc import Awaitable, Callable

from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)


class TaskQueueError(Exception):
    """The job row was saved, but the task could not be handed to Celery."""


async def commit_and_enqueue(
    db: AsyncSession,
    task,
    job_id: int,
    mark_failed: Callable[[str], Awaitable[object]],
) -> None:
    """Commit the job, then publish its task.

    The worker reads the job in its own session, so publishing before the commit lets it
    look for a row that is not visible yet. If publishing fails, the committed job is marked
    as failed instead of staying `in_queue` forever.
    """
    await commit_and_enqueue_many(db, task, [job_id], lambda _job_id, message: mark_failed(message))


async def commit_and_enqueue_many(
    db: AsyncSession,
    task,
    job_ids: list[int],
    mark_failed: Callable[[int, str], Awaitable[object]],
) -> None:
    """commit_and_enqueue for several jobs; every job is published (or marked failed) before raising."""
    await db.commit()
    failed: list[int] = []
    for job_id in job_ids:
        try:
            task.delay(job_id)
        except Exception as exc:
            logger.error(f"Could not queue {task.name} for job {job_id}: {exc}")
            await mark_failed(job_id, f"Could not queue the task: {exc}")
            failed.append(job_id)
    if failed:
        await db.commit()
        job_list = ", ".join(str(job_id) for job_id in failed)
        raise TaskQueueError(f"Could not queue the task for job {job_list}")
