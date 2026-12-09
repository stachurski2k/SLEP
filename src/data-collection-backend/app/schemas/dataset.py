from pydantic import BaseModel, ConfigDict

from app.schemas.user import UserRefSchema


class DatasetSchema(BaseModel):
    id: int
    name: str
    description: str
    created_by: UserRefSchema | None = None
    # Bytes in S3 of the measured videos and landmark files; None when nothing is measured yet.
    size_bytes: int | None = None

    model_config = ConfigDict(from_attributes=True)


class ClassClipCountSchema(BaseModel):
    id: int
    name: str
    clips_count: int


class DatasetStatsSchema(BaseModel):
    videos_count: int
    clips_count: int
    videos_without_clips_count: int
    # Bytes in S3 of the measured videos and landmark files (None when none is measured) and the
    # number of videos whose size is not measured yet (left out of size_bytes).
    size_bytes: int | None = None
    unmeasured_videos_count: int = 0
    # Only the classes with at least one clip in the dataset.
    classes: list[ClassClipCountSchema]
