from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.videos.schemas import (
    ClipRequest,
    LandmarkCreateRequest,
    LandmarkUpdateRequest,
    RecomputeLandmarksRequest,
    VideoBulkDeleteRequest,
    VideoCreateRequest,
    VideoUpdateRequest,
)
from app.crud.video import VideoCrud
from app.dependencies import get_current_user, get_db, get_s3
from app.models.user import User
from app.schemas.clip import ClipSchema
from app.schemas.landmark import LandmarkSchema
from app.schemas.landmark_job import LandmarkJobSchema
from app.schemas.video import VideoSchema, VideoSummarySchema
from app.services.s3 import S3Service
from app.services.video import LandmarksBusyError, VideoService, VideosNotFoundError

router = APIRouter(prefix="/videos", tags=["videos"])

MAX_PAGE_SIZE = 200
TOTAL_COUNT_HEADER = "X-Total-Count"


# ------------------------------------------------------------------
# Video
# ------------------------------------------------------------------
@router.get("/", response_model=list[VideoSummarySchema])
async def list_videos(
    response: Response,
    page: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=MAX_PAGE_SIZE),
    dataset_id: int | None = None,
    unassigned: bool = False,
    name: str | None = None,
    gesture_class: str | None = None,
    unlabeled: bool = False,
    author: str | None = None,
    db: AsyncSession = Depends(get_db),
):
    """One page of videos, oldest first; X-Total-Count holds the number of all matching videos.

    With unassigned=true only videos without a dataset (e.g. left by a deleted dataset).
    name and gesture_class keep videos whose name, or the class of one of whose clips, contains
    the text (ignoring case); author keeps videos whose author's e-mail contains it; unlabeled=true
    keeps videos without clips. All filters must hold.
    """
    if unassigned and dataset_id is not None:
        raise HTTPException(status_code=400, detail="Use either dataset_id or unassigned")
    crud = VideoCrud(db)
    filters = dict(name=name, gesture_class=gesture_class, unlabeled=unlabeled, author=author)
    response.headers[TOTAL_COUNT_HEADER] = str(await crud.count(dataset_id, unassigned, **filters))
    return await crud.read_list(page, limit, dataset_id, unassigned, **filters)


@router.get("/{video_id}", response_model=VideoSchema)
async def get_video(video_id: int, db: AsyncSession = Depends(get_db)):
    result = await VideoCrud(db).read(video_id)
    if not result:
        raise HTTPException(status_code=404, detail="Video not found")
    return result


@router.patch("/{video_id}", response_model=VideoSummarySchema)
async def update_video(video_id: int, body: VideoUpdateRequest, db: AsyncSession = Depends(get_db)):
    result = await VideoCrud(db).update(video_id, body.name, body.description, body.fps, body.total_length_seconds, body.dataset_id)
    if not result:
        raise HTTPException(status_code=404, detail="Video not found")
    return result


@router.post("/bulk-delete", status_code=204)
async def delete_videos(
    body: VideoBulkDeleteRequest,
    db: AsyncSession = Depends(get_db),
    s3: S3Service = Depends(get_s3),
):
    """Delete several videos with their clips, landmarks and files; all or none."""
    try:
        await VideoService(db).delete_videos(body.video_ids, s3)
    except VideosNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.post("/recompute-landmarks", response_model=list[LandmarkJobSchema], status_code=202)
async def recompute_landmarks(body: RecomputeLandmarksRequest, db: AsyncSession = Depends(get_db)):
    """Queue the landmarks of the videos to be computed again; all or none.

    404 when a video does not exist, 409 when one is already queued or being recomputed.
    """
    try:
        return await VideoService(db).recompute_landmarks(body.video_ids)
    except VideosNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except LandmarksBusyError as exc:
        raise HTTPException(status_code=409, detail=str(exc))


@router.delete("/{video_id}", status_code=204)
async def delete_video(
    video_id: int, db: AsyncSession = Depends(get_db), s3: S3Service = Depends(get_s3)
):
    deleted = await VideoService(db).delete_video(video_id, s3)
    if not deleted:
        raise HTTPException(status_code=404, detail="Video not found")


# ------------------------------------------------------------------
# Clips
# ------------------------------------------------------------------

@router.get("/{video_id}/clips", response_model=list[ClipSchema])
async def list_clips(
    video_id: int,
    response: Response,
    gesture_class_id: int | None = None,
    gesture_type_id: int | None = None,
    page: int = Query(0, ge=0),
    limit: int | None = Query(None, ge=1, le=MAX_PAGE_SIZE),
    db: AsyncSession = Depends(get_db),
):
    """The video's clips in timeline order; with limit one page of them. X-Total-Count holds the
    number of all matching clips."""
    clips, total = await VideoCrud(db).read_clips(
        video_id, gesture_class_id, gesture_type_id, page, limit
    )
    response.headers[TOTAL_COUNT_HEADER] = str(total)
    return clips


@router.post("/{video_id}/clips", response_model=ClipSchema)
async def add_clip(
    video_id: int,
    body: ClipRequest,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    result = await VideoCrud(db).add_clip(
        video_id,
        body.start_frame_index,
        body.end_frame_index,
        body.gesture_class_id,
        body.gesture_type_id,
        owner_id=user.id,
    )
    if not result:
        raise HTTPException(status_code=404, detail="Video not found")
    return result


@router.patch("/clips/{clip_id}", response_model=ClipSchema)
async def update_clip(
    clip_id: int,
    body: ClipRequest,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    result = await VideoCrud(db).update_clip(
        clip_id,
        body.start_frame_index,
        body.end_frame_index,
        body.gesture_class_id,
        body.gesture_type_id,
        owner_id=user.id,
    )
    if not result:
        raise HTTPException(status_code=404, detail="Clip not found")
    return result


@router.delete("/clips/{clip_id}", status_code=204)
async def delete_clip(clip_id: int, db: AsyncSession = Depends(get_db)):
    deleted = await VideoCrud(db).delete_clip(clip_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Clip not found")


# ------------------------------------------------------------------
# Landmarks
# ------------------------------------------------------------------

@router.get("/{video_id}/landmarks", response_model=list[LandmarkSchema])
async def list_landmarks(video_id: int, db: AsyncSession = Depends(get_db)):
    return await VideoCrud(db).read_landmarks(video_id)


@router.post("/{video_id}/landmarks", response_model=LandmarkSchema)
async def add_landmark(video_id: int, body: LandmarkCreateRequest, db: AsyncSession = Depends(get_db)):
    result = await VideoCrud(db).add_landmark(
        video_id, body.filepath, body.landmark_on_video_preview_path
    )
    if not result:
        raise HTTPException(status_code=404, detail="Video not found")
    return result


@router.patch("/landmarks/{landmark_id}", response_model=LandmarkSchema)
async def update_landmark(landmark_id: int, body: LandmarkUpdateRequest, db: AsyncSession = Depends(get_db)):
    result = await VideoCrud(db).update_landmark(landmark_id, body.landmark_on_video_preview_path)
    if not result:
        raise HTTPException(status_code=404, detail="Landmark not found")
    return result


@router.delete("/landmarks/{landmark_id}", status_code=204)
async def delete_landmark(
    landmark_id: int, db: AsyncSession = Depends(get_db), s3: S3Service = Depends(get_s3)
):
    deleted = await VideoService(db).delete_landmark(landmark_id, s3)
    if not deleted:
        raise HTTPException(status_code=404, detail="Landmark not found")
