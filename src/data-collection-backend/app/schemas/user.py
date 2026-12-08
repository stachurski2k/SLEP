from datetime import datetime

from pydantic import BaseModel, ConfigDict

from app.models.user import UserRoleEnum


class UserRefSchema(BaseModel):
    """Who added or owns a record."""
    id: int
    email: str

    model_config = ConfigDict(from_attributes=True)


class UserSchema(UserRefSchema):
    role: UserRoleEnum
    created_at: datetime
