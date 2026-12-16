from datetime import datetime, timezone

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import func, select

from app.models.import_video_job import ImportVideoJob, ImportVideoJobStatusEnum
from app.schemas.import_video_job import ImportVideoJobSchema


class ImportVideoJobCrud:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def create(
        self,
        video_name: str,
        video_filepath: str,
        video_description: str,
        dataset_id: int | None = None,
        *,
        gesture_class_id: int | None = None,
        gesture_type_id: int | None = None,
        clip_start_seconds: float | None = None,
        clip_end_seconds: float | None = None,
        duration_seconds: float | None = None,
        created_by_id: int | None = None,
        import_dataset_job_id: int | None = None,
    ) -> ImportVideoJobSchema:
        now = datetime.now(timezone.utc)
        job = ImportVideoJob(
            status=ImportVideoJobStatusEnum.in_queue,
            created_at=now,
            updated_at=now,
            video_name=video_name,
            video_filepath=video_filepath,
            video_description=video_description,
            dataset_id=dataset_id,
            gesture_class_id=gesture_class_id,
            gesture_type_id=gesture_type_id,
            clip_start_seconds=clip_start_seconds,
            clip_end_seconds=clip_end_seconds,
            duration_seconds=duration_seconds,
            created_by_id=created_by_id,
            import_dataset_job_id=import_dataset_job_id,
        )
        self.db.add(job)
        await self.db.flush()
        await self.db.refresh(job)
        return ImportVideoJobSchema.model_validate(job)

    async def read(self, job_id: int) -> ImportVideoJobSchema | None:
        result = await self.db.get(ImportVideoJob, job_id)
        if not result:
            return None
        return ImportVideoJobSchema.model_validate(result)

    async def read_list(
        self,
        page: int = 0,
        limit: int = 100,
        dataset_id: int | None = None,
        unfinished: bool = False,
    ) -> list[ImportVideoJobSchema]:
        """Newest first, optionally only the imports into one dataset or those not done."""
        query = select(ImportVideoJob)
        if dataset_id is not None:
            query = query.where(ImportVideoJob.dataset_id == dataset_id)
        if unfinished:
            query = query.where(ImportVideoJob.status != ImportVideoJobStatusEnum.done)
        result = await self.db.execute(
            query.order_by(ImportVideoJob.id.desc()).offset(page * limit).limit(limit)
        )
        return [ImportVideoJobSchema.model_validate(row) for row in result.scalars().all()]

    async def update_status(
        self,
        job_id: int,
        status: ImportVideoJobStatusEnum,
        error_message: str | None = None,
        video_id: int | None = None,
    ) -> ImportVideoJobSchema | None:
        job = await self.db.get(ImportVideoJob, job_id)
        if not job:
            return None
        job.status = status
        job.updated_at = datetime.now(timezone.utc)
        job.error_message = error_message
        job.video_id = video_id
        await self.db.flush()
        await self.db.refresh(job)
        return ImportVideoJobSchema.model_validate(job)

    async def is_file_used_by_other_jobs(self, key: str, job_id: int) -> bool:
        """Whether another import still to be processed reads this file (e.g. a duplicate submission).

        A finished import no longer needs it: its video keeps its own normalized copy.
        """
        count = await self.db.scalar(
            select(func.count())
            .select_from(ImportVideoJob)
            .where(
                ImportVideoJob.video_filepath == key,
                ImportVideoJob.id != job_id,
                ImportVideoJob.status.in_(
                    [ImportVideoJobStatusEnum.in_queue, ImportVideoJobStatusEnum.processing]
                ),
            )
        )
        return count > 0

    async def delete(self, job_id: int) -> bool:
        job = await self.db.get(ImportVideoJob, job_id)
        if not job:
            return False
        await self.db.delete(job)
        await self.db.flush()
        return True
