from pydantic import BaseModel, Field


class VideoCreateRequest(BaseModel):
    name: str
    filepath: str
    description: str = ""
    fps: float = 0
    total_length_seconds: float = 0
    dataset_id: int | None = None


class VideoBulkDeleteRequest(BaseModel):
    video_ids: list[int] = Field(min_length=1)


class RecomputeLandmarksRequest(BaseModel):
    video_ids: list[int] = Field(min_length=1)


class VideoUpdateRequest(BaseModel):
    """Frame rate and length come from the file (set by the worker), so they are not editable."""
    name: str
    description: str
    dataset_id: int | None = None


class ClipRequest(BaseModel):
    start_frame_index: int
    end_frame_index: int
    gesture_class_id: int
    gesture_type_id: int


class LandmarkCreateRequest(BaseModel):
    filepath: str
    landmark_on_video_preview_path: str | None = None


class LandmarkUpdateRequest(BaseModel):
    landmark_on_video_preview_path: str | None
