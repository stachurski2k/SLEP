from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, UploadFile, status
from fastapi.concurrency import run_in_threadpool

from modules.auth.presentation.dependencies import get_current_user_id, require_admin

from ...application.commands import (
    CreateExerciseCommand,
    CreateMediaCommand,
    UpdateExerciseCommand,
    ValidateAnswerCommand,
)
from ...application.interfaces import ExerciseApplicationService
from ...domain.exceptions import ExerciseNotFoundError, LessonNotFoundError
from ...domain.value_objects import MediaType
from ...infrastructure.media_storage import S3MediaStorage
from ..dependencies import get_exercise_service, get_media_storage
from ..schemas import (
    ExerciseCreateRequest,
    ExercisePublicResponse,
    ExerciseResponse,
    ExerciseUpdateRequest,
    MediaUploadResponse,
    ValidateAnswerRequest,
    ValidationResultResponse,
)

exercise_router = APIRouter(prefix="/exercises", tags=["Exercises"])

MAX_MEDIA_BYTES = 50 * 1024 * 1024
# Typ pliku -> (rozszerzenie, rodzaj medium ćwiczenia)
MEDIA_FORMATS = {
    "video/mp4": ("mp4", MediaType.VIDEO),
    "video/webm": ("webm", MediaType.VIDEO),
    "image/png": ("png", MediaType.IMAGE),
    "image/jpeg": ("jpg", MediaType.IMAGE),
    "image/gif": ("gif", MediaType.IMAGE),
    "image/webp": ("webp", MediaType.IMAGE),
}


@exercise_router.post(
    "/media",
    response_model=MediaUploadResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_admin)],
)
async def upload_exercise_media(
    file: UploadFile,
    storage: S3MediaStorage = Depends(get_media_storage),
) -> MediaUploadResponse:
    """Wgrywa film albo obraz wzorcowy do MinIO; zwrócony adres wpisuje się w media ćwiczenia."""
    media_format = MEDIA_FORMATS.get(file.content_type or "")
    if media_format is None:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail="Supported files: MP4, WebM, PNG, JPEG, GIF, WebP.",
        )
    data = await file.read(MAX_MEDIA_BYTES + 1)
    if len(data) > MAX_MEDIA_BYTES:
        raise HTTPException(status_code=status.HTTP_413_CONTENT_TOO_LARGE, detail="File is larger than 50 MB.")
    if not data:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="File is empty.")
    extension, media_type = media_format
    url = await run_in_threadpool(storage.save, data, file.content_type, extension)
    return MediaUploadResponse(type=media_type, url=url)


@exercise_router.post(
    "/for-lesson/{lesson_id}",
    response_model=ExerciseResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_admin)],
)
async def create_exercise(
    lesson_id: UUID,
    schema: ExerciseCreateRequest,
    service: ExerciseApplicationService = Depends(get_exercise_service),
) -> ExerciseResponse:
    command = CreateExerciseCommand(
        lessonId=lesson_id,
        type=schema.type.value,
        difficulty=schema.difficulty.value,
        points=schema.points,
        content=schema.content,
        answer=schema.answer,
        instructions=schema.instructions,
        mediaList=[
            CreateMediaCommand(type=m.type.value, url=m.url) for m in schema.media
        ],
    )
    try:
        exercise = await service.createExercise(command)
        return ExerciseResponse.model_validate(exercise)
    except LessonNotFoundError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))


@exercise_router.get(
    "/by-lesson/{lesson_id}",
    response_model=list[ExercisePublicResponse],
    dependencies=[Depends(get_current_user_id)],
)
async def get_exercises_by_lesson(
    lesson_id: UUID,
    service: ExerciseApplicationService = Depends(get_exercise_service),
) -> list[ExercisePublicResponse]:
    exercises = await service.getExercisesByLesson(lesson_id)
    return [ExercisePublicResponse.model_validate(e) for e in exercises]


@exercise_router.get(
    "/by-lesson/{lesson_id}/full",
    response_model=list[ExerciseResponse],
    dependencies=[Depends(require_admin)],
)
async def get_exercises_by_lesson_full(
    lesson_id: UUID,
    service: ExerciseApplicationService = Depends(get_exercise_service),
) -> list[ExerciseResponse]:
    exercises = await service.getExercisesByLessonFull(lesson_id)
    return [ExerciseResponse.model_validate(e) for e in exercises]


@exercise_router.get(
    "/{exercise_id}",
    response_model=ExercisePublicResponse,
    dependencies=[Depends(get_current_user_id)],
)
async def get_exercise_public(
    exercise_id: UUID,
    service: ExerciseApplicationService = Depends(get_exercise_service),
) -> ExercisePublicResponse:
    exercise = await service.getExercisePublic(exercise_id)
    if exercise is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Exercise with ID '{exercise_id}' not found.",
        )
    return ExercisePublicResponse.model_validate(exercise)


@exercise_router.get(
    "/{exercise_id}/full",
    response_model=ExerciseResponse,
    dependencies=[Depends(require_admin)],
)
async def get_exercise_full(
    exercise_id: UUID,
    service: ExerciseApplicationService = Depends(get_exercise_service),
) -> ExerciseResponse:
    exercise = await service.getExercise(exercise_id)
    if exercise is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Exercise with ID '{exercise_id}' not found.",
        )
    return ExerciseResponse.model_validate(exercise)


@exercise_router.put(
    "/{exercise_id}",
    response_model=ExerciseResponse,
    dependencies=[Depends(require_admin)],
)
async def update_exercise(
    exercise_id: UUID,
    schema: ExerciseUpdateRequest,
    service: ExerciseApplicationService = Depends(get_exercise_service),
) -> ExerciseResponse:
    command = UpdateExerciseCommand(
        exerciseId=exercise_id,
        type=schema.type.value,
        difficulty=schema.difficulty.value,
        points=schema.points,
        content=schema.content,
        answer=schema.answer,
        instructions=schema.instructions,
        mediaList=[
            CreateMediaCommand(type=m.type.value, url=m.url) for m in schema.media
        ],
    )
    try:
        exercise = await service.updateExercise(command)
        return ExerciseResponse.model_validate(exercise)
    except ExerciseNotFoundError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))


@exercise_router.delete(
    "/{exercise_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(require_admin)],
)
async def delete_exercise(
    exercise_id: UUID,
    service: ExerciseApplicationService = Depends(get_exercise_service),
) -> None:
    try:
        await service.deleteExercise(exercise_id)
    except ExerciseNotFoundError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))


@exercise_router.post(
    "/{exercise_id}/validate",
    response_model=ValidationResultResponse,
    dependencies=[Depends(get_current_user_id)],
)
async def validate_exercise_answer(
    exercise_id: UUID,
    schema: ValidateAnswerRequest,
    service: ExerciseApplicationService = Depends(get_exercise_service),
) -> ValidationResultResponse:
    command = ValidateAnswerCommand(
        exerciseId=exercise_id,
        submittedAnswer=schema.submittedAnswer,
    )
    try:
        result = await service.validateAnswer(command)
        return ValidationResultResponse.model_validate(result)
    except ExerciseNotFoundError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))
