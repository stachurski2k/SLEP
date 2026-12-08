from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.auth.schemas import (
    AuthResponse,
    LoginRequest,
    RefreshRequest,
    RegisterRequest,
    TokenResponse,
)
from app.dependencies import get_current_user, get_db
from app.models.user import User
from app.schemas.user import UserSchema
from app.services.auth import (
    AuthService,
    EmailTakenError,
    InvalidCredentialsError,
    InvalidTokenError,
)

# Open to everyone: these endpoints are how a user gets the token the rest of the API requires.
router = APIRouter(prefix="/auth", tags=["auth"])


def auth_response(user: User, tokens) -> AuthResponse:
    return AuthResponse(
        user=UserSchema.model_validate(user),
        access_token=tokens.access_token,
        refresh_token=tokens.refresh_token,
    )


@router.post("/register", response_model=AuthResponse, status_code=201)
async def register(body: RegisterRequest, db: AsyncSession = Depends(get_db)):
    """Open registration; a new account gets the role "user"."""
    try:
        user, tokens = await AuthService(db).register(body.email, body.password)
    except EmailTakenError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    return auth_response(user, tokens)


@router.post("/login", response_model=AuthResponse)
async def login(body: LoginRequest, db: AsyncSession = Depends(get_db)):
    try:
        user, tokens = await AuthService(db).login(body.email, body.password)
    except InvalidCredentialsError as exc:
        raise HTTPException(status_code=401, detail=str(exc))
    return auth_response(user, tokens)


@router.post("/refresh", response_model=TokenResponse)
async def refresh(body: RefreshRequest, db: AsyncSession = Depends(get_db)):
    try:
        tokens = await AuthService(db).refresh(body.refresh_token)
    except InvalidTokenError as exc:
        raise HTTPException(status_code=401, detail=str(exc))
    return TokenResponse(access_token=tokens.access_token, refresh_token=tokens.refresh_token)


@router.post("/logout", status_code=204)
async def logout(body: RefreshRequest, db: AsyncSession = Depends(get_db)):
    await AuthService(db).logout(body.refresh_token)


@router.get("/me", response_model=UserSchema)
async def me(user: User = Depends(get_current_user)):
    return user
