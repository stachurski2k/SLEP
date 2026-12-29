from datetime import datetime, timezone

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import delete, func, select

from app.models.dataset import Dataset
from app.models.exported_dataset import ExportedDataset
from app.models.export_dataset_job import ExportDatasetJob, ExportDatasetJobStatusEnum, ExportFormatEnum
from app.schemas.export_dataset_job import ExportDatasetJobListItemSchema, ExportDatasetJobSchema


class ExportDatasetJobCrud:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def create(
        self,
        original_dataset_id: int,
        format: ExportFormatEnum = ExportFormatEnum.sequences,
        created_by_id: int | None = None,
    ) -> ExportDatasetJobSchema:
        now = datetime.now(timezone.utc)
        job = ExportDatasetJob(
            original_dataset_id=original_dataset_id,
            status=ExportDatasetJobStatusEnum.in_queue,
            format=format,
            created_at=now,
            updated_at=now,
            created_by_id=created_by_id,
        )
        self.db.add(job)
        await self.db.flush()
        await self.db.refresh(job)
        return ExportDatasetJobSchema.model_validate(job)

    async def read(self, job_id: int) -> ExportDatasetJobSchema | None:
        result = await self.db.get(ExportDatasetJob, job_id)
        if not result:
            return None
        return ExportDatasetJobSchema.model_validate(result)

    async def count_unfinished_for_dataset(self, dataset_id: int) -> int:
        """Exports of the dataset that are queued or being processed."""
        return await self.db.scalar(
            select(func.count())
            .select_from(ExportDatasetJob)
            .where(
                ExportDatasetJob.original_dataset_id == dataset_id,
                ExportDatasetJob.status.in_(
                    [ExportDatasetJobStatusEnum.in_queue, ExportDatasetJobStatusEnum.processing]
                ),
            )
        )

    async def delete_failed_for_dataset(self, dataset_id: int) -> None:
        await self.db.execute(
            delete(ExportDatasetJob).where(
                ExportDatasetJob.original_dataset_id == dataset_id,
                ExportDatasetJob.status == ExportDatasetJobStatusEnum.error,
            )
        )

    async def read_list(self, page: int = 0, limit: int = 100) -> list[ExportDatasetJobListItemSchema]:
        """Newest first, with the name of the exported dataset."""
        # A finished export outlives its dataset; its name then comes from the exported dataset's copy.
        dataset_name = func.coalesce(
            Dataset.name, ExportedDataset.original_dataset_name, "Deleted dataset"
        )
        result = await self.db.execute(
            select(ExportDatasetJob, dataset_name, ExportedDataset.size_bytes)
            .outerjoin(Dataset, Dataset.id == ExportDatasetJob.original_dataset_id)
            .outerjoin(ExportedDataset, ExportedDataset.id == ExportDatasetJob.exported_dataset_id)
            .order_by(ExportDatasetJob.created_at.desc(), ExportDatasetJob.id.desc())
            .offset(page * limit)
            .limit(limit)
        )
        return [
            ExportDatasetJobListItemSchema(
                **ExportDatasetJobSchema.model_validate(job).model_dump(),
                dataset_name=dataset_name,
                size_bytes=size_bytes,
            )
            for job, dataset_name, size_bytes in result.all()
        ]

    async def update_status(
        self,
        job_id: int,
        status: ExportDatasetJobStatusEnum,
        error_message: str | None = None,
        exported_dataset_id: int | None = None,
    ) -> ExportDatasetJobSchema | None:
        job = await self.db.get(ExportDatasetJob, job_id)
        if not job:
            return None
        job.status = status
        job.updated_at = datetime.now(timezone.utc)
        job.error_message = error_message
        job.exported_dataset_id = exported_dataset_id
        await self.db.flush()
        await self.db.refresh(job)
        return ExportDatasetJobSchema.model_validate(job)

    async def delete(self, job_id: int) -> bool:
        job = await self.db.get(ExportDatasetJob, job_id)
        if not job:
            return False
        await self.db.delete(job)
        await self.db.flush()
        return True
