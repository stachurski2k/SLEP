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
