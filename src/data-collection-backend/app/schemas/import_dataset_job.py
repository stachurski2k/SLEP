from datetime import datetime

from pydantic import BaseModel, ConfigDict

from app.models.import_dataset_job import ImportDatasetJobStatusEnum


class ImportDatasetJobSchema(BaseModel):
    id: int
    status: ImportDatasetJobStatusEnum
    created_at: datetime
    updated_at: datetime
    archive_filepath: str
    archive_name: str
    dataset_name: str
    dataset_description: str
    dataset_id: int | None
    video_count: int | None
    created_class_count: int | None
    error_message: str | None
    created_by_id: int | None = None

    # Import video jobs of the archive's videos by state: queued or processing, done, failed.
    videos_pending: int = 0
    videos_done: int = 0
    videos_failed: int = 0

    model_config = ConfigDict(from_attributes=True)
