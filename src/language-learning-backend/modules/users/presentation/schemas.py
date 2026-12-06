from pydantic import ConfigDict
from datetime import datetime
from uuid import UUID
from ..domain.value_objects import Theme
from pydantic import Field, field_validator
from pydantic import BaseModel



# --- REQUESTS SCHEMAS

class UserCreateRequest(BaseModel):
    email: str = Field(..., description="User email")
    username: str = Field(..., min_length=3, max_length=30)
    displayName: str = Field(...,min_length=2, max_length=30)
    country: str | None = Field(default=None)

class UpdateProfileRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    displayName: str = Field(..., min_length=1, max_length=100)
    country: str | None = Field(default=None, pattern=r"^[A-Z]{2}$")

    @field_validator("country", mode="before")
    @classmethod
    def normalize_country(cls, value):
        if isinstance(value, str):
            return value.strip().upper() or None
        return value

class UpdatePreferencesRequest(BaseModel):
    notificationsEnabled: bool = Field(default=False)
    theme: Theme = Field(...)
    dailyGoal: int = Field(..., ge=0, le=2147483647)


class UpdateAccountSettingsRequest(UpdateProfileRequest, UpdatePreferencesRequest):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")


# --- RESPONSES SCHEMAS


class UserResponse(BaseModel):
    """
    Response send back to user in UserDTO format
    """
    model_config = ConfigDict(from_attributes=True, str_strip_whitespace=True, extra='forbid')

    id: UUID
    email: str
    username: str
    role: str
    createdAt: datetime
    displayName: str
    country: str | None
    notificationsEnabled: bool
    theme: str
    dailyGoal: int
