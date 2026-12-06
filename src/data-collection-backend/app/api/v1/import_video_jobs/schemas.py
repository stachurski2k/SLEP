from pydantic import BaseModel, Field, model_validator


class ImportVideoJobClipFields(BaseModel):
    """Optional clip that the worker creates together with the imported video."""

    gesture_class_id: int | None = None
    gesture_type_id: int | None = None
    clip_start_seconds: float | None = Field(default=None, ge=0)
    clip_end_seconds: float | None = Field(default=None, gt=0)
    duration_seconds: float | None = Field(default=None, gt=0)

    @model_validator(mode="after")
    def check_clip_fields(self):
        if (self.gesture_class_id is None) != (self.gesture_type_id is None):
            raise ValueError("gesture_class_id and gesture_type_id must be provided together")
        if (
            self.clip_start_seconds is not None
            and self.clip_end_seconds is not None
            and self.clip_start_seconds >= self.clip_end_seconds
        ):
            raise ValueError("clip_start_seconds must be lower than clip_end_seconds")
        return self


class ImportVideoJobCreateRequest(ImportVideoJobClipFields):
    video_name: str
    video_filepath: str
    video_description: str
    dataset_id: int | None = None


class ImportVideoUploadForm(ImportVideoJobClipFields):
    """Form fields sent together with the video file in a multipart upload."""

    video_name: str
    video_description: str = ""
    dataset_id: int | None = None
