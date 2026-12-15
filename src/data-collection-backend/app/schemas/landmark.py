# app/schemas/landmark.py
from pydantic import BaseModel, ConfigDict

class LandmarkSchema(BaseModel):
    id: int
    filepath: str
    landmark_on_video_preview_path: str | None
    # Frame times (.npy, seconds per landmark row); None for landmarks computed before they were stored.
    timestamps_filepath: str | None = None
    size_bytes: int | None = None

    model_config = ConfigDict(from_attributes=True)