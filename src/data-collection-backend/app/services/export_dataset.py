from sqlalchemy.ext.asyncio import AsyncSession
from app.crud.export_dataset_job import ExportDatasetJobCrud
from app.models.export_dataset_job import ExportDatasetJobStatusEnum
from app.schemas.export_dataset_job import ExportDatasetJobSchema
from app.services.task_queue import commit_and_enqueue
from app.workers.tasks import export_dataset_task

class ExportDatasetService:
    def __init__(self, db: AsyncSession):
        self.db = db
        self.crud = ExportDatasetJobCrud(db)

    async def create_export_job(self, original_dataset_id: int) -> ExportDatasetJobSchema:
        job = await self.crud.create(original_dataset_id)
        await commit_and_enqueue(
            self.db,
            export_dataset_task,
            job.id,
            lambda message: self.crud.update_status(
                job.id, ExportDatasetJobStatusEnum.error, error_message=message
            ),
        )
        return ExportDatasetJobSchema.model_validate(job)
