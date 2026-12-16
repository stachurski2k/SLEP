from datetime import datetime, timezone

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.import_dataset_job import ImportDatasetJob, ImportDatasetJobStatusEnum
from app.models.import_video_job import ImportVideoJob, ImportVideoJobStatusEnum
from app.schemas.import_dataset_job import ImportDatasetJobSchema

UNFINISHED = [ImportDatasetJobStatusEnum.in_queue, ImportDatasetJobStatusEnum.processing]
PENDING_VIDEOS = [ImportVideoJobStatusEnum.in_queue, ImportVideoJobStatusEnum.processing]


class ImportDatasetJobCrud:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def create(
        self,
        archive_filepath: str,
        archive_name: str,
        dataset_name: str,
        dataset_description: str,
        created_by_id: int | None = None,
    ) -> ImportDatasetJobSchema:
        now = datetime.now(timezone.utc)
        job = ImportDatasetJob(
            status=ImportDatasetJobStatusEnum.in_queue,
            created_at=now,
            updated_at=now,
            archive_filepath=archive_filepath,
            archive_name=archive_name,
            dataset_name=dataset_name,
            dataset_description=dataset_description,
            created_by_id=created_by_id,
        )
        self.db.add(job)
        await self.db.flush()
        await self.db.refresh(job)
        return ImportDatasetJobSchema.model_validate(job)

    async def read(self, job_id: int) -> ImportDatasetJobSchema | None:
        job = await self.db.get(ImportDatasetJob, job_id)
        if not job:
            return None
        return (await self._with_progress([job]))[0]

    async def read_list(
        self, page: int = 0, limit: int = 100, unfinished: bool = False
    ) -> list[ImportDatasetJobSchema]:
        """Newest first; with unfinished=true only the imports not done yet: still unpacking,
        failed, or with videos still being imported."""
        query = select(ImportDatasetJob)
        if unfinished:
            has_pending_videos = (
                select(ImportVideoJob.id)
                .where(
                    ImportVideoJob.import_dataset_job_id == ImportDatasetJob.id,
                    ImportVideoJob.status.in_(PENDING_VIDEOS),
                )
                .exists()
            )
            query = query.where(
                or_(ImportDatasetJob.status != ImportDatasetJobStatusEnum.done, has_pending_videos)
            )
        result = await self.db.execute(
            query.order_by(ImportDatasetJob.id.desc()).offset(page * limit).limit(limit)
        )
        return await self._with_progress(list(result.scalars().all()))

    async def _with_progress(self, jobs: list[ImportDatasetJob]) -> list[ImportDatasetJobSchema]:
        counts: dict[int, dict[ImportVideoJobStatusEnum, int]] = {}
        if jobs:
            rows = await self.db.execute(
                select(ImportVideoJob.import_dataset_job_id, ImportVideoJob.status, func.count())
                .where(ImportVideoJob.import_dataset_job_id.in_([job.id for job in jobs]))
                .group_by(ImportVideoJob.import_dataset_job_id, ImportVideoJob.status)
            )
            for job_id, status, count in rows.all():
                counts.setdefault(job_id, {})[status] = count
        result = []
        for job in jobs:
            by_status = counts.get(job.id, {})
            result.append(
                ImportDatasetJobSchema.model_validate(job).model_copy(
                    update={
                        "videos_pending": sum(by_status.get(status, 0) for status in PENDING_VIDEOS),
                        "videos_done": by_status.get(ImportVideoJobStatusEnum.done, 0),
                        "videos_failed": by_status.get(ImportVideoJobStatusEnum.error, 0),
                    }
                )
            )
        return result

    async def name_reserved(self, name: str) -> bool:
        """Whether an import not unpacked yet will create a dataset with this name."""
        found = await self.db.scalar(
            select(ImportDatasetJob.id)
            .where(
                func.lower(func.trim(ImportDatasetJob.dataset_name)) == name.strip().lower(),
                ImportDatasetJob.status.in_(UNFINISHED),
            )
            .limit(1)
        )
        return found is not None

    async def update_status(
        self,
        job_id: int,
        status: ImportDatasetJobStatusEnum,
        error_message: str | None = None,
        *,
        dataset_id: int | None = None,
        video_count: int | None = None,
        created_class_count: int | None = None,
    ) -> None:
        job = await self.db.get(ImportDatasetJob, job_id)
        if not job:
            return
        job.status = status
        job.updated_at = datetime.now(timezone.utc)
        job.error_message = error_message
        if dataset_id is not None:
            job.dataset_id = dataset_id
            job.video_count = video_count
            job.created_class_count = created_class_count
        await self.db.flush()
