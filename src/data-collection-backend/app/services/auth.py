"""Accounts: password login, access tokens (JWT) and rotated refresh tokens."""
import hashlib
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

import bcrypt
import jwt
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import config
from app.crud.user import RefreshTokenCrud, UserCrud
from app.models.user import User

JWT_ALGORITHM = "HS256"
MIN_PASSWORD_LENGTH = 5


class EmailTakenError(Exception):
    pass


class InvalidCredentialsError(Exception):
    pass


class InvalidTokenError(Exception):
    pass


@dataclass
class TokenPair:
    access_token: str
    refresh_token: str


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode(), password_hash.encode())
    except ValueError:
        return False


def normalize_email(email: str) -> str:
    return email.strip().lower()


def create_access_token(user_id: int) -> str:
    # Only the user id: the role is read from the database on every request, so a changed role
    # applies at once.
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user_id),
        "type": "access",
        "iat": now,
        "exp": now + timedelta(minutes=config.access_token_minutes),
    }
    return jwt.encode(payload, config.jwt_secret, algorithm=JWT_ALGORITHM)


def decode_access_token(token: str) -> int:
    """The user id of a valid access token; InvalidTokenError otherwise (also when expired)."""
    try:
        payload = jwt.decode(token, config.jwt_secret, algorithms=[JWT_ALGORITHM])
        if payload.get("type") != "access":
            raise InvalidTokenError("Not an access token")
        return int(payload["sub"])
    except (jwt.PyJWTError, KeyError, ValueError) as exc:
        raise InvalidTokenError(str(exc)) from exc


def hash_refresh_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


class AuthService:
    def __init__(self, db: AsyncSession):
        self.users = UserCrud(db)
        self.refresh_tokens = RefreshTokenCrud(db)

    async def register(self, email: str, password: str) -> tuple[User, TokenPair]:
        email = normalize_email(email)
        if await self.users.read_by_email(email):
            raise EmailTakenError(f"An account with e-mail {email} already exists")
        user = await self.users.create(email, hash_password(password))
        return user, await self._issue_tokens(user.id)

    async def login(self, email: str, password: str) -> tuple[User, TokenPair]:
        user = await self.users.read_by_email(normalize_email(email))
        if not user or not verify_password(password, user.password_hash):
            raise InvalidCredentialsError("Invalid e-mail or password")
        return user, await self._issue_tokens(user.id)

    async def refresh(self, refresh_token: str) -> TokenPair:
        """Exchange a refresh token for a new pair; the old one stops working (rotation)."""
        stored = await self.refresh_tokens.lock_by_hash(hash_refresh_token(refresh_token))
        if (
            not stored
            or stored.revoked_at is not None
            or stored.expires_at <= datetime.now(timezone.utc)
        ):
            raise InvalidTokenError("Refresh token is invalid, expired or revoked")
        stored.revoked_at = datetime.now(timezone.utc)
        return await self._issue_tokens(stored.user_id)

    async def logout(self, refresh_token: str) -> None:
        await self.refresh_tokens.revoke(hash_refresh_token(refresh_token))

    async def _issue_tokens(self, user_id: int) -> TokenPair:
        refresh_token = secrets.token_urlsafe(48)
        await self.refresh_tokens.create(
            user_id,
            hash_refresh_token(refresh_token),
            datetime.now(timezone.utc) + timedelta(days=config.refresh_token_days),
        )
        return TokenPair(access_token=create_access_token(user_id), refresh_token=refresh_token)
