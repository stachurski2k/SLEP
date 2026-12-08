from datetime import datetime, timezone

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.user import RefreshToken, User, UserRoleEnum


class UserCrud:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def create(self, email: str, password_hash: str) -> User:
        user = User(email=email, password_hash=password_hash, role=UserRoleEnum.user,
                    created_at=datetime.now(timezone.utc))
        self.db.add(user)
        await self.db.flush()
        return user

    async def read(self, user_id: int) -> User | None:
        return await self.db.get(User, user_id)

    async def read_by_email(self, email: str) -> User | None:
        result = await self.db.execute(select(User).where(User.email == email))
        return result.scalar_one_or_none()

    async def read_list(self, page: int = 0, limit: int = 100) -> list[User]:
        result = await self.db.execute(select(User).order_by(User.id).offset(page * limit).limit(limit))
        return list(result.scalars().all())

    async def set_role(self, user_id: int, role: UserRoleEnum) -> User | None:
        user = await self.db.get(User, user_id)
        if not user:
            return None
        user.role = role
        await self.db.flush()
        return user


class RefreshTokenCrud:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def create(self, user_id: int, token_hash: str, expires_at: datetime) -> None:
        self.db.add(RefreshToken(user_id=user_id, token_hash=token_hash, expires_at=expires_at))
        await self.db.flush()

    async def lock_by_hash(self, token_hash: str) -> RefreshToken | None:
        """Lock the token row, so two refreshes with the same token cannot both succeed."""
        result = await self.db.execute(
            select(RefreshToken).where(RefreshToken.token_hash == token_hash).with_for_update()
        )
        return result.scalar_one_or_none()

    async def revoke(self, token_hash: str) -> None:
        await self.db.execute(
            update(RefreshToken)
            .where(RefreshToken.token_hash == token_hash, RefreshToken.revoked_at.is_(None))
            .values(revoked_at=datetime.now(timezone.utc))
        )
