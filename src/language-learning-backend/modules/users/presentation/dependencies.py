from uuid import UUID

from fastapi import Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from shared.database import get_db
from modules.auth.infrastructure.models import UserCredentialsModel
from modules.auth.presentation.dependencies import get_current_user_id

from ..application.commands import EnsureUserAccountCommand
from ..application.dtos import UserDTO
from ..application.services import UserApplicationServiceImpl
from ..application.interfaces import UserApplicationService
from ..infrastructure.postgres_user_repository import PostgresUserRepository


async def get_user_service(
    db: AsyncSession = Depends(get_db),
) -> UserApplicationService:
    """Dependency provider injecting repository into application service."""
    repository = PostgresUserRepository(session=db)
    return UserApplicationServiceImpl(user_repository=repository)


async def get_current_account(
    user_id: UUID = Depends(get_current_user_id),
    db: AsyncSession = Depends(get_db),
    service: UserApplicationService = Depends(get_user_service),
) -> UserDTO:
    # Serialize first-time provisioning across concurrent requests for one account.
    result = await db.execute(
        select(UserCredentialsModel)
        .where(UserCredentialsModel.id == user_id)
        .with_for_update()
    )
    credentials = result.scalar_one_or_none()
    if credentials is None:
        raise HTTPException(status_code=401, detail="Account no longer exists.")
    return await service.ensureAccount(EnsureUserAccountCommand(
        userId=credentials.id,
        email=credentials.email,
        role=credentials.role,
        createdAt=credentials.created_at,
    ))


async def require_user_access(
    user_id: UUID,
    account: UserDTO = Depends(get_current_account),
) -> None:
    if account.id != user_id and account.role != "admin":
        raise HTTPException(status_code=403, detail="You cannot access another user's settings.")
