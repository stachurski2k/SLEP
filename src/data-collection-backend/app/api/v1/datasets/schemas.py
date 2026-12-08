from pydantic import BaseModel, Field


class DatasetRequest(BaseModel):
    name: str
    description: str


class AssignVideosRequest(BaseModel):
    video_ids: list[int] = Field(min_length=1)
