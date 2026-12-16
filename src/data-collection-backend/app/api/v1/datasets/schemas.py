from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints

# Unique among datasets, ignoring case and surrounding spaces (which are dropped).
DatasetName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class DatasetRequest(BaseModel):
    name: DatasetName
    description: str


class AssignVideosRequest(BaseModel):
    video_ids: list[int] = Field(min_length=1)
