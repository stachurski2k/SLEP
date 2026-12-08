from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.exceptions import RequestValidationError
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.import_video_jobs.schemas import (
    ImportVideoJobClipFields,
    ImportVideoJobCreateRequest,
    ImportVideoUploadForm,
)
from app.crud.import_video_job import ImportVideoJobCrud
from app.dependencies import get_current_user, get_db, get_s3
from app.models.user import User
from app.schemas.import_video_job import ImportVideoJobSchema
from app.services.s3 import S3Service
from app.services.video import VideoService

router = APIRouter(prefix="/import-video-jobs", tags=["import-video-jobs"])

MAX_UPLOAD_BYTES = 200 * 1024 * 1024


@router.post("/", response_model=ImportVideoJobSchema)
async def create_import_video_job(
    body: ImportVideoJobCreateRequest,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    clip_fields = body.model_dump(include=set(ImportVideoJobClipFields.model_fields))
    return await VideoService(db).create_video_import_job(
        body.video_name,
        body.video_filepath,
        body.video_description,
        body.dataset_id,
        created_by_id=user.id,
        **clip_fields,
    )


def get_upload_form(
    video_name: Annotated[str, Form()],
    video_description: Annotated[str, Form()] = "",
    dataset_id: Annotated[int | None, Form()] = None,
    gesture_class_id: Annotated[int | None, Form()] = None,
    gesture_type_id: Annotated[int | None, Form()] = None,
    clip_start_seconds: Annotated[float | None, Form()] = None,
    clip_end_seconds: Annotated[float | None, Form()] = None,
    duration_seconds: Annotated[float | None, Form()] = None,
) -> ImportVideoUploadForm:
    # A Form() model can't be combined with File() in one request, so build it by hand.
    try:
        return ImportVideoUploadForm(
            video_name=video_name,
            video_description=video_description,
            dataset_id=dataset_id,
            gesture_class_id=gesture_class_id,
            gesture_type_id=gesture_type_id,
            clip_start_seconds=clip_start_seconds,
            clip_end_seconds=clip_end_seconds,
            duration_seconds=duration_seconds,
        )
    except ValidationError as exc:
        raise RequestValidationError(exc.errors(include_url=False, include_context=False)) from exc


@router.post("/upload", response_model=ImportVideoJobSchema)
async def upload_import_video_job(
    video: Annotated[UploadFile, File()],
    form: ImportVideoUploadForm = Depends(get_upload_form),
    db: AsyncSession = Depends(get_db),
    s3: S3Service = Depends(get_s3),
    user: User = Depends(get_current_user),
):
    """Upload a video through the API (no presigned URL) and queue its import."""
    content_type = (video.content_type or "").split(";")[0]
    if not content_type.startswith("video/"):
        raise HTTPException(status_code=415, detail=f"Unsupported content type: {video.content_type}")

    data = await video.read()
    if not data:
        raise HTTPException(status_code=400, detail="Uploaded video is empty")
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="Uploaded video is too large")

    clip_fields = form.model_dump(include=set(ImportVideoJobClipFields.model_fields))
    return await VideoService(db).upload_and_create_video_import_job(
        s3,
        data,
        video.filename or "recording.webm",
        content_type,
        form.video_name,
        form.video_description,
        form.dataset_id,
        created_by_id=user.id,
        **clip_fields,
    )


@router.get("/", response_model=list[ImportVideoJobSchema])
async def list_import_video_jobs(
    page: int = 0,
    limit: int = 100,
    dataset_id: int | None = None,
    unfinished: bool = False,
    db: AsyncSession = Depends(get_db),
):
    """Newest first; with dataset_id only the imports into that dataset, with unfinished=true
    only those not done (queued, processing or failed)."""
    return await ImportVideoJobCrud(db).read_list(page, limit, dataset_id, unfinished)


@router.get("/{job_id}", response_model=ImportVideoJobSchema)
async def get_import_video_job(job_id: int, db: AsyncSession = Depends(get_db)):
    result = await ImportVideoJobCrud(db).read(job_id)
    if not result:
        raise HTTPException(status_code=404, detail="Import video job not found")
    return result


@router.delete("/{job_id}", status_code=204)
async def delete_import_video_job(job_id: int, db: AsyncSession = Depends(get_db)):
    deleted = await ImportVideoJobCrud(db).delete(job_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Import video job not found")
