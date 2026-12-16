from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.datasets.router import ensure_name_free
from app.api.v1.import_dataset_jobs.schemas import ImportDatasetJobCreateRequest
from app.crud.import_dataset_job import ImportDatasetJobCrud
from app.dependencies import get_current_user, get_db, get_s3
from app.models.user import User
from app.schemas.import_dataset_job import ImportDatasetJobSchema
from app.services.dataset_archive import ARCHIVE_PREFIX, MAX_ARCHIVE_BYTES
from app.services.dataset import DatasetService
from app.services.s3 import S3Service

router = APIRouter(prefix="/import-dataset-jobs", tags=["import-dataset-jobs"])


@router.post("/", response_model=ImportDatasetJobSchema)
async def create_import_dataset_job(
    body: ImportDatasetJobCreateRequest,
    db: AsyncSession = Depends(get_db),
    s3: S3Service = Depends(get_s3),
    user: User = Depends(get_current_user),
):
    """Queue the import of an uploaded zip archive as a new dataset (one folder per gesture class).

    The archive is uploaded first through POST /s3/upload-url with a key under dataset-imports/.
    """
    if not body.archive_filepath.startswith(ARCHIVE_PREFIX) or ".." in body.archive_filepath:
        raise HTTPException(status_code=400, detail=f"The archive must be uploaded under {ARCHIVE_PREFIX}")
    size = s3.size(body.archive_filepath)
    if size is None:
        raise HTTPException(status_code=400, detail="The archive was not uploaded")
    if size > MAX_ARCHIVE_BYTES:
        s3.delete(body.archive_filepath)
        raise HTTPException(status_code=413, detail="The archive is larger than 1 GB")
    await ensure_name_free(db, body.dataset_name)
    return await DatasetService(db).create_import_job(
        body.archive_filepath,
        body.archive_name,
        body.dataset_name,
        body.dataset_description,
        created_by_id=user.id,
    )


@router.get("/", response_model=list[ImportDatasetJobSchema])
async def list_import_dataset_jobs(
    page: int = 0, limit: int = 100, unfinished: bool = False, db: AsyncSession = Depends(get_db)
):
    """Newest first, with the progress of the archive's videos; with unfinished=true only the
    imports still unpacking, failed, or with videos still being imported."""
    return await ImportDatasetJobCrud(db).read_list(page, limit, unfinished)


@router.get("/{job_id}", response_model=ImportDatasetJobSchema)
async def get_import_dataset_job(job_id: int, db: AsyncSession = Depends(get_db)):
    result = await ImportDatasetJobCrud(db).read(job_id)
    if not result:
        raise HTTPException(status_code=404, detail="Import dataset job not found")
    return result
