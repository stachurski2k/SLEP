from pydantic import BaseModel, ConfigDict

from app.schemas.user import UserRefSchema


class DatasetSchema(BaseModel):
    id: int
    name: str
    description: str
    created_by: UserRefSchema | None = None

    model_config = ConfigDict(from_attributes=True)
