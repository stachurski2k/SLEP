import logging
import os

from sqlalchemy.ext.asyncio import AsyncSession
from app.crud.export_dataset_job import ExportDatasetJobCrud
from app.crud.exported_dataset import ExportedDatasetCrud
from app.models.export_dataset_job import ExportDatasetJobStatusEnum, ExportFormatEnum
from app.schemas.export_dataset_job import ExportDatasetJobSchema
from app.services.s3 import S3Service
from app.services.task_queue import commit_and_enqueue
from app.workers.tasks import export_dataset_task

logger = logging.getLogger(__name__)


class ExportJobNotFoundError(Exception):
    pass


class ExportJobConflictError(Exception):
    """The job is in a state that does not allow the operation (e.g. not finished yet)."""


class ExportDatasetService:
    def __init__(self, db: AsyncSession):
        self.db = db
        self.crud = ExportDatasetJobCrud(db)
        self.exported_crud = ExportedDatasetCrud(db)

    async def create_export_job(
        self,
        original_dataset_id: int,
        format: ExportFormatEnum = ExportFormatEnum.sequences,
        created_by_id: int | None = None,
    ) -> ExportDatasetJobSchema:
        job = await self.crud.create(original_dataset_id, format, created_by_id=created_by_id)
        await commit_and_enqueue(
            self.db,
            export_dataset_task,
            job.id,
            lambda message: self.crud.update_status(
                job.id, ExportDatasetJobStatusEnum.error, error_message=message
            ),
        )
        return ExportDatasetJobSchema.model_validate(job)

    async def get_download_url(self, job_id: int, s3: S3Service) -> str:
        job = await self.crud.read(job_id)
        if not job:
            raise ExportJobNotFoundError()
        if job.status != ExportDatasetJobStatusEnum.done or job.exported_dataset_id is None:
            raise ExportJobConflictError("Export is not finished yet")
        exported = await self.exported_crud.read(job.exported_dataset_id)
        if not exported:
            raise ExportJobNotFoundError()
        return s3.get_download_url(exported.filepath, filename=os.path.basename(exported.filepath))

    async def delete_export_job(self, job_id: int, s3: S3Service) -> None:
        """Delete the job, its exported dataset record and the zip in S3.

        A job that is being processed cannot be deleted, because the worker would still write its
        result. A queued job can: the worker then finds no job and drops the task.
        """
        job = await self.crud.read(job_id)
        if not job:
            raise ExportJobNotFoundError()
        if job.status == ExportDatasetJobStatusEnum.processing:
            raise ExportJobConflictError("Export is being processed, try again when it finishes")

        exported = None
        if job.exported_dataset_id is not None:
            exported = await self.exported_crud.read(job.exported_dataset_id)
            await self.exported_crud.delete(job.exported_dataset_id)
        await self.crud.delete(job_id)
        await self.db.commit()

        # The file goes last: if this fails we only leave an orphaned zip, never a record without a file.
        if exported:
            try:
                s3.delete(exported.filepath)
            except Exception as exc:
                logger.warning(f"Could not delete export file {exported.filepath}: {exc}")
