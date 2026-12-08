from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.landmark_job import ACTIVE_LANDMARK_JOB_STATUSES, LandmarkJob, LandmarkJobStatusEnum
from app.schemas.landmark_job import LandmarkJobSchema


class LandmarkJobCrud:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def create_many(self, video_ids: list[int]) -> list[LandmarkJobSchema]:
        now = datetime.now(timezone.utc)
        jobs = [
            LandmarkJob(
                video_id=video_id,
                status=LandmarkJobStatusEnum.in_queue,
                created_at=now,
                updated_at=now,
            )
            for video_id in video_ids
        ]
        self.db.add_all(jobs)
        await self.db.flush()
        return [LandmarkJobSchema.model_validate(job) for job in jobs]

    async def read(self, job_id: int) -> LandmarkJobSchema | None:
        job = await self.db.get(LandmarkJob, job_id)
        return LandmarkJobSchema.model_validate(job) if job else None

    async def update_status(
        self, job_id: int, status: LandmarkJobStatusEnum, error_message: str | None = None
    ) -> None:
        job = await self.db.get(LandmarkJob, job_id)
        if not job:
            return
        job.status = status
        job.updated_at = datetime.now(timezone.utc)
        job.error_message = error_message
        await self.db.flush()

    async def read_active_video_ids(self, video_ids: list[int]) -> list[int]:
        """Videos among these whose landmarks are queued or being recomputed."""
        result = await self.db.execute(
            select(LandmarkJob.video_id).where(
                LandmarkJob.video_id.in_(video_ids),
                LandmarkJob.status.in_(ACTIVE_LANDMARK_JOB_STATUSES),
            )
        )
        return list(result.scalars().all())

    async def read_latest_for_videos(self, video_ids: list[int]) -> dict[int, LandmarkJobSchema]:
        """The most recent recomputation of each video (its current status)."""
        if not video_ids:
            return {}
        result = await self.db.execute(
            select(LandmarkJob)
            .where(LandmarkJob.video_id.in_(video_ids))
            .distinct(LandmarkJob.video_id)
            .order_by(LandmarkJob.video_id, LandmarkJob.id.desc())
        )
        return {
            job.video_id: LandmarkJobSchema.model_validate(job) for job in result.scalars().all()
        }
