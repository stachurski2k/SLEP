from collections.abc import AsyncGenerator

from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import config
from app.crud.user import UserCrud
from app.crud.video import VideoCrud
from app.db.database import AsyncSessionLocal
from app.models.user import User, UserRoleEnum
from app.services.auth import InvalidTokenError, decode_access_token
from app.services.s3 import S3Service
from app.services.video import VideoService


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    async with AsyncSessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise


async def get_video_crud(db:AsyncSession = Depends(get_db)):
    return VideoCrud(db)

async def get_video_service(db: AsyncSession = Depends(get_db), crud: VideoCrud = Depends(get_video_crud)):
    return VideoService(db,crud)

async def get_s3(request: Request):
    return S3Service(public_url=config.s3_public_url or get_s3_public_url(request))


def get_s3_public_url(request: Request) -> str:
    """Address of S3 as seen by the browser.

    Behind the data-collection-frontend nginx (X-Forwarded-Host set) S3 is proxied on the same
    origin, so presigned URLs work from the HTTPS page. Otherwise S3 is reached directly on :9000.
    """
    forwarded_host = request.headers.get("x-forwarded-host")
    if forwarded_host:
        proto = request.headers.get("x-forwarded-proto", "http")
        return f"{proto}://{forwarded_host}"
    return f"http://{request.url.hostname}:9000"


bearer = HTTPBearer(auto_error=False)


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
    db: AsyncSession = Depends(get_db),
) -> User:
    """The logged-in user from the Bearer access token; 401 without a valid one."""
    unauthorized = HTTPException(
        status_code=401, detail="Not logged in", headers={"WWW-Authenticate": "Bearer"}
    )
    if not credentials:
        raise unauthorized
    try:
        user_id = decode_access_token(credentials.credentials)
    except InvalidTokenError:
        raise unauthorized
    user = await UserCrud(db).read(user_id)
    if not user:
        raise unauthorized
    return user


async def require_admin(user: User = Depends(get_current_user)) -> User:
    if user.role != UserRoleEnum.admin:
        raise HTTPException(status_code=403, detail="Only an administrator can do this")
    return user
