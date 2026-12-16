from datetime import datetime

from pydantic import BaseModel, ConfigDict

from app.models.import_video_job import ImportVideoJobStatusEnum


class ImportVideoJobSchema(BaseModel):
    id: int
    status: ImportVideoJobStatusEnum
    created_at: datetime
    updated_at: datetime
    video_name: str
    video_filepath: str
    video_description: str
    dataset_id: int | None
    gesture_class_id: int | None
    gesture_type_id: int | None
    clip_start_seconds: float | None
    clip_end_seconds: float | None
    duration_seconds: float | None
    error_message: str | None
    video_id: int | None
    # Becomes the author of the imported video.
    created_by_id: int | None = None
    # The dataset import (zip archive) the video came from.
    import_dataset_job_id: int | None = None

    model_config = ConfigDict(from_attributes=True)
