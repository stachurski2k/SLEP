"""Modele języków w model-service: odczyt dla zalogowanych, podmiana i ustawienia fabryczne dla administratora."""
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status

from modules.auth.presentation.dependencies import get_current_user_id, require_admin
from modules.learning.domain.value_objects import SignLanguage

from ..infrastructure.model_service_client import (
    ModelServiceClient,
    ModelServiceError,
    ModelServiceUnavailableError,
)
from .dependencies import get_model_service_client
from .schemas import LanguageModelResponse

models_router = APIRouter(prefix="/models", tags=["Models"])


def _http_error(exc: Exception) -> HTTPException:
    if isinstance(exc, ModelServiceUnavailableError):
        return HTTPException(status_code=status.HTTP_502_BAD_GATEWAY,
                             detail="Usługa rozpoznawania (model-service) nie odpowiada.")
    assert isinstance(exc, ModelServiceError)
    if exc.status_code == status.HTTP_403_FORBIDDEN:
        # Odmowa dotyczy tokenu backendu, a nie uprawnień administratora LL.
        return HTTPException(status_code=status.HTTP_502_BAD_GATEWAY,
                             detail=f"model-service odrzucił token backendu (MODEL_SERVICE_ADMIN_TOKEN): {exc.detail}")
    return HTTPException(status_code=exc.status_code, detail=exc.detail)


@models_router.get("", response_model=list[LanguageModelResponse], dependencies=[Depends(get_current_user_id)])
async def list_models(client: ModelServiceClient = Depends(get_model_service_client)) -> list[LanguageModelResponse]:
    try:
        rows = await client.list_models()
    except (ModelServiceError, ModelServiceUnavailableError) as exc:
        raise _http_error(exc) from exc
    return [LanguageModelResponse(**row) for row in rows if row["language"] in SignLanguage._value2member_map_]


@models_router.put("/{language}", response_model=LanguageModelResponse, dependencies=[Depends(require_admin)])
async def replace_model(
    language: SignLanguage,
    package: UploadFile = File(...),
    client: ModelServiceClient = Depends(get_model_service_client),
) -> LanguageModelResponse:
    """Podmienia model języka zipem z `isolated-sign-trainer publish`; poprzedni działa, dopóki nowy się nie wczyta."""
    content = await package.read()
    try:
        row = await client.replace_model(language.value, package.filename or "", content)
    except (ModelServiceError, ModelServiceUnavailableError) as exc:
        raise _http_error(exc) from exc
    return LanguageModelResponse(**row)


@models_router.post("/factory-reset", response_model=list[LanguageModelResponse],
                    dependencies=[Depends(require_admin)])
async def factory_reset(client: ModelServiceClient = Depends(get_model_service_client)) -> list[LanguageModelResponse]:
    """Zastępuje modele wszystkich języków pakietami z wydania GitHub `models`."""
    try:
        rows = await client.factory_reset()
    except (ModelServiceError, ModelServiceUnavailableError) as exc:
        raise _http_error(exc) from exc
    return [LanguageModelResponse(**row) for row in rows if row["language"] in SignLanguage._value2member_map_]
