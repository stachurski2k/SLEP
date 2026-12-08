from pydantic import BaseModel, Field, field_validator

from app.schemas.user import UserSchema
from app.services.auth import MIN_PASSWORD_LENGTH


class RegisterRequest(BaseModel):
    email: str = Field(pattern=r"^\s*[^@\s]+@[^@\s]+\.[^@\s]+\s*$", max_length=254)
    password: str = Field(min_length=MIN_PASSWORD_LENGTH)

    @field_validator("password")
    @classmethod
    def fits_bcrypt(cls, password: str) -> str:
        # bcrypt uses at most 72 bytes (fewer characters with Polish letters).
        if len(password.encode()) > 72:
            raise ValueError("The password can have at most 72 bytes")
        return password


class LoginRequest(BaseModel):
    email: str
    password: str


class RefreshRequest(BaseModel):
    refresh_token: str


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"


class AuthResponse(TokenResponse):
    user: UserSchema
