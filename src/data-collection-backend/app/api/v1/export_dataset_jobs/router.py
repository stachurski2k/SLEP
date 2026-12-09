from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.export_dataset_jobs.schemas import ExportDatasetJobCreateRequest
from app.api.v1.s3.schemas import DownloadUrlResponse
from app.crud.export_dataset_job import ExportDatasetJobCrud
from app.dependencies import get_current_user, get_db, get_s3, require_admin
from app.models.user import User
from app.schemas.export_dataset_job import ExportDatasetJobListItemSchema, ExportDatasetJobSchema
from app.services.export_dataset import (
    ExportDatasetService,
    ExportJobConflictError,
    ExportJobNotFoundError,
)
from app.services.s3 import S3Service

router = APIRouter(prefix="/export-dataset-jobs", tags=["export-dataset-jobs"])


@router.post("/", response_model=ExportDatasetJobSchema)
async def create_export_dataset_job(
    body: ExportDatasetJobCreateRequest,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    return await ExportDatasetService(db).create_export_job(
        body.original_dataset_id, body.format, created_by_id=user.id
    )


@router.get("/", response_model=list[ExportDatasetJobListItemSchema])
async def list_export_dataset_jobs(page: int = 0, limit: int = 100, db: AsyncSession = Depends(get_db)):
    return await ExportDatasetJobCrud(db).read_list(page, limit)


@router.get("/{job_id}", response_model=ExportDatasetJobSchema)
async def get_export_dataset_job(job_id: int, db: AsyncSession = Depends(get_db)):
    result = await ExportDatasetJobCrud(db).read(job_id)
    if not result:
        raise HTTPException(status_code=404, detail="Export dataset job not found")
    return result


@router.get("/{job_id}/download-url", response_model=DownloadUrlResponse)
async def get_export_download_url(
    job_id: int, db: AsyncSession = Depends(get_db), s3: S3Service = Depends(get_s3)
):
    try:
        url = await ExportDatasetService(db).get_download_url(job_id, s3)
    except ExportJobNotFoundError:
        raise HTTPException(status_code=404, detail="Export dataset job not found")
    except ExportJobConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    return DownloadUrlResponse(url=url)


@router.delete("/{job_id}", status_code=204, dependencies=[Depends(require_admin)])
async def delete_export_dataset_job(
    job_id: int, db: AsyncSession = Depends(get_db), s3: S3Service = Depends(get_s3)
):
    try:
        await ExportDatasetService(db).delete_export_job(job_id, s3)
    except ExportJobNotFoundError:
        raise HTTPException(status_code=404, detail="Export dataset job not found")
    except ExportJobConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
