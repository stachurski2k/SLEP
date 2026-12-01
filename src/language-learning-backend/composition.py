"""Application wiring for services and persistence adapters."""

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from modules.auth.infrastructure.repositories import PostgresUserCredentialsRepository
from modules.users.application.interfaces import UserApplicationService
from modules.users.application.services import UserApplicationServiceImpl
from modules.users.infrastructure.postgres_user_repository import PostgresUserRepository
from shared.database import get_db


async def build_user_service(
    db: AsyncSession = Depends(get_db),
) -> UserApplicationService:
    # Both repositories share the transaction, including the provisioning lock.
    return UserApplicationServiceImpl(
        user_repository=PostgresUserRepository(session=db),
        credentials_repository=PostgresUserCredentialsRepository(session=db),
    )
