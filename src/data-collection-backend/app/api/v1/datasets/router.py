from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.datasets.schemas import AssignVideosRequest, DatasetRequest
from app.crud.dataset import DatasetCrud
from app.crud.import_dataset_job import ImportDatasetJobCrud
from app.dependencies import get_current_user, get_db, get_s3, require_admin
from app.models.user import User
from app.schemas.dataset import DatasetSchema, DatasetStatsSchema
from app.schemas.landmark_job import LandmarkJobSchema
from app.services.dataset import (
    DatasetConflictError,
    DatasetNotFoundError,
    DatasetService,
    VideosNotFoundError,
)
from app.services.s3 import S3Service
from app.services.video import VideoService

router = APIRouter(prefix="/datasets", tags=["datasets"])


NAME_TAKEN = "A dataset with this name already exists"


async def ensure_name_free(db: AsyncSession, name: str, dataset_id: int | None = None) -> None:
    """409 when another dataset or a dataset import still in progress has the name."""
    if await DatasetCrud(db).name_taken(name, exclude_id=dataset_id):
        raise HTTPException(status_code=409, detail=NAME_TAKEN)
    if await ImportDatasetJobCrud(db).name_reserved(name):
        raise HTTPException(status_code=409, detail="A dataset with this name is being imported")


@router.post("/", response_model=DatasetSchema)
async def create_dataset(
    body: DatasetRequest, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)
):
    await ensure_name_free(db, body.name)
    try:
        return await DatasetCrud(db).create(body.name, body.description, created_by_id=user.id)
    except IntegrityError:  # the same name saved in the meantime (unique index)
        raise HTTPException(status_code=409, detail=NAME_TAKEN)


@router.get("/", response_model=list[DatasetSchema])
async def list_datasets(page: int = 0, limit: int = 100, db: AsyncSession = Depends(get_db)):
    return await DatasetCrud(db).read_list(page, limit)


@router.get("/{dataset_id}", response_model=DatasetSchema)
async def get_dataset(dataset_id: int, db: AsyncSession = Depends(get_db)):
    result = await DatasetCrud(db).read(dataset_id)
    if not result:
        raise HTTPException(status_code=404, detail="Dataset not found")
    return result


@router.get("/{dataset_id}/stats", response_model=DatasetStatsSchema)
async def get_dataset_stats(dataset_id: int, db: AsyncSession = Depends(get_db)):
    """Videos, clips and clips per gesture class of the dataset."""
    crud = DatasetCrud(db)
    if not await crud.read(dataset_id):
        raise HTTPException(status_code=404, detail="Dataset not found")
    return await crud.read_stats(dataset_id)


@router.patch("/{dataset_id}", response_model=DatasetSchema)
async def update_dataset(dataset_id: int, body: DatasetRequest, db: AsyncSession = Depends(get_db)):
    await ensure_name_free(db, body.name, dataset_id)
    try:
        result = await DatasetCrud(db).update(dataset_id, body.name, body.description)
    except IntegrityError:
        raise HTTPException(status_code=409, detail=NAME_TAKEN)
    if not result:
        raise HTTPException(status_code=404, detail="Dataset not found")
    return result


@router.delete("/{dataset_id}", status_code=204, dependencies=[Depends(require_admin)])
async def delete_dataset(
    dataset_id: int,
    delete_videos: bool = False,
    db: AsyncSession = Depends(get_db),
    s3: S3Service = Depends(get_s3),
):
    """Delete the dataset; with delete_videos=true also its videos, clips, landmarks and files."""
    try:
        await DatasetService(db).delete_dataset(dataset_id, delete_videos, s3)
    except DatasetNotFoundError:
        raise HTTPException(status_code=404, detail="Dataset not found")
    except DatasetConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc))


@router.post("/{dataset_id}/videos", status_code=204)
async def assign_videos_to_dataset(
    dataset_id: int, body: AssignVideosRequest, db: AsyncSession = Depends(get_db)
):
    """Add videos without a dataset (GET /videos/?unassigned=true) to this dataset."""
    try:
        await DatasetService(db).assign_videos(dataset_id, body.video_ids)
    except DatasetNotFoundError:
        raise HTTPException(status_code=404, detail="Dataset not found")
    except VideosNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except DatasetConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc))


@router.post(
    "/{dataset_id}/recompute-landmarks", response_model=list[LandmarkJobSchema], status_code=202
)
async def recompute_dataset_landmarks(dataset_id: int, db: AsyncSession = Depends(get_db)):
    """Queue the landmarks of every video in the dataset to be computed again.

    Videos already queued or being recomputed are left out; the response lists the queued jobs.
    """
    if not await DatasetCrud(db).read(dataset_id):
        raise HTTPException(status_code=404, detail="Dataset not found")
    return await VideoService(db).recompute_dataset_landmarks(dataset_id)
