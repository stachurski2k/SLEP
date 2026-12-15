# app/schemas/video.py
from pydantic import BaseModel, ConfigDict
from app.schemas.clip import ClipSchema
from app.schemas.landmark import LandmarkSchema
from app.schemas.landmark_job import LandmarkJobSchema
from app.schemas.user import UserRefSchema


class VideoSummarySchema(BaseModel):
    id: int
    name: str
    filepath: str
    # Average frame rate, for display.
    fps: float
    # Length of the video file.
    total_length_seconds: float
    # Bytes in S3 of the video and of its landmark files; None until measured (import or recompute).
    size_bytes: int | None = None
    landmarks_size_bytes: int | None = None
    # Clips of the video (0: not labeled yet); filled by the video list.
    clips_count: int = 0
    # Latest landmark recomputation, None when the landmarks were never recomputed.
    landmarks_job: LandmarkJobSchema | None = None
    created_by: UserRefSchema | None = None

    model_config = ConfigDict(from_attributes=True)


class VideoSchema(BaseModel):
    id: int
    name: str
    filepath: str
    description: str
    # Average frame rate; places the landmark rows only when they have no frame times.
    fps: float
    landmarks_job: LandmarkJobSchema | None = None
    total_length_seconds: float
    # The file is in the normalized format (False: imported before normalization, not recomputed yet).
    normalized: bool = False
    size_bytes: int | None = None
    dataset_id: int | None
    created_by: UserRefSchema | None = None
    landmarks: list[LandmarkSchema] = []
    clips: list[ClipSchema] = []

    model_config = ConfigDict(from_attributes=True)