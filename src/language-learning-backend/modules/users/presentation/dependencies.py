from uuid import UUID

from fastapi import Depends, HTTPException
from modules.auth.presentation.dependencies import get_current_user_id

from ..application.commands import GetOrProvisionAccountCommand
from ..application.dtos import UserDTO
from ..application.interfaces import UserApplicationService
from ..domain.exceptions import UserNotFoundError


async def get_user_service() -> UserApplicationService:
    """Service dependency supplied by the application's composition root."""
    raise NotImplementedError("User service dependency has not been configured.")


async def get_current_account(
    user_id: UUID = Depends(get_current_user_id),
    service: UserApplicationService = Depends(get_user_service),
) -> UserDTO:
    try:
        return await service.getOrProvisionAccount(
            GetOrProvisionAccountCommand(userId=user_id),
        )
    except UserNotFoundError as error:
        raise HTTPException(status_code=401, detail=str(error)) from error


async def require_user_access(
    user_id: UUID,
    account: UserDTO = Depends(get_current_account),
) -> None:
    if account.id != user_id and account.role != "admin":
        raise HTTPException(status_code=403, detail="You cannot access another user's settings.")
