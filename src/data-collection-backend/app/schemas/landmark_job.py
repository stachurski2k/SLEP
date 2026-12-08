from datetime import datetime

from pydantic import BaseModel, ConfigDict

from app.models.landmark_job import LandmarkJobStatusEnum


class LandmarkJobSchema(BaseModel):
    id: int
    video_id: int
    status: LandmarkJobStatusEnum
    created_at: datetime
    updated_at: datetime
    error_message: str | None

    model_config = ConfigDict(from_attributes=True)
