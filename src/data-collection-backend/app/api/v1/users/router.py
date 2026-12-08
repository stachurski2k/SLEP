from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.crud.user import UserCrud
from app.dependencies import get_db, require_admin
from app.models.user import User, UserRoleEnum
from app.schemas.user import UserSchema

router = APIRouter(prefix="/users", tags=["users"], dependencies=[Depends(require_admin)])


class RoleRequest(BaseModel):
    role: UserRoleEnum


@router.get("/", response_model=list[UserSchema])
async def list_users(page: int = 0, limit: int = 100, db: AsyncSession = Depends(get_db)):
    return await UserCrud(db).read_list(page, limit)


@router.patch("/{user_id}/role", response_model=UserSchema)
async def set_user_role(
    user_id: int,
    body: RoleRequest,
    db: AsyncSession = Depends(get_db),
    admin: User = Depends(require_admin),
):
    # An administrator cannot demote themselves, so there is always at least one left.
    if user_id == admin.id and body.role != UserRoleEnum.admin:
        raise HTTPException(status_code=409, detail="You cannot take the administrator role from yourself")
    user = await UserCrud(db).set_role(user_id, body.role)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    return user
