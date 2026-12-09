from datetime import datetime

from pydantic import BaseModel, ConfigDict

from app.schemas.user import UserRefSchema


class ExportedDatasetSchema(BaseModel):
    id: int
    filepath: str
    size_bytes: int | None = None
    videos_count: int
    created_at: datetime
    original_dataset_id: int
    original_dataset_name: str
    original_dataset_description: str
    created_by: UserRefSchema | None = None

    model_config = ConfigDict(from_attributes=True)
