import asyncio
import logging
import re
import secrets

from sqlalchemy.ext.asyncio import AsyncSession

from app.crud.import_video_job import ImportVideoJobCrud
from app.crud.landmark_job import LandmarkJobCrud
from app.crud.video import VideoCrud
from app.models.import_video_job import ImportVideoJobStatusEnum
from app.models.landmark_job import LandmarkJobStatusEnum
from app.schemas.import_video_job import ImportVideoJobSchema
from app.schemas.landmark_job import LandmarkJobSchema
from app.schemas.video import VideoSchema, VideoSummarySchema
from app.services.s3 import S3Service
from app.services.task_queue import commit_and_enqueue, commit_and_enqueue_many
from app.workers.tasks import process_video, recompute_landmarks

logger = logging.getLogger(__name__)


class VideosNotFoundError(Exception):
    pass


class LandmarksBusyError(Exception):
    """Some of the videos already have a landmark recomputation queued or running."""


class VideoService:
    def __init__(self, db: AsyncSession):
        self.db = db
        self.import_crud = ImportVideoJobCrud(db)
        self.video_crud = VideoCrud(db)

    async def delete_video(self, video_id: int, s3: S3Service) -> bool:
        """Delete the video with its clips and landmarks, then its files in S3."""
        keys = await self.video_crud.delete(video_id)
        if keys is None:
            return False
        await commit_and_delete_files(self.db, await self.video_crud.unused_files(keys), s3)
        return True

    async def delete_videos(self, video_ids: list[int], s3: S3Service) -> None:
        """Delete several videos at once, all or none (any missing id deletes nothing)."""
        video_ids = list(dict.fromkeys(video_ids))
        videos = await self.video_crud.lock_many(video_ids)
        missing = sorted(set(video_ids) - {video.id for video in videos})
        if missing:
            raise VideosNotFoundError(f"Videos not found: {missing}")
        keys: list[str] = []
        for video_id in video_ids:
            keys += await self.video_crud.delete(video_id) or []
        # Checked once all records are gone, so a file shared by two deleted videos is removed too.
        await commit_and_delete_files(self.db, await self.video_crud.unused_files(keys), s3)

    async def recompute_landmarks(self, video_ids: list[int]) -> list[LandmarkJobSchema]:
        """Queue a landmark recomputation for each video; all or none.

        Rejected when a video is missing or already being recomputed. The video rows stay locked
        until commit, so two requests for the same video cannot both pass the check (the partial
        unique index on active jobs backs this up).
        """
        video_ids = list(dict.fromkeys(video_ids))
        videos = await self.video_crud.lock_many(video_ids)
        missing = sorted(set(video_ids) - {video.id for video in videos})
        if missing:
            raise VideosNotFoundError(f"Videos not found: {missing}")
        busy = set(await LandmarkJobCrud(self.db).read_active_video_ids(video_ids))
        if busy:
            names = ", ".join(video.name for video in videos if video.id in busy)
            raise LandmarksBusyError(f"Landmarks are already being recomputed for: {names}")
        return await self._queue_recomputations(video_ids)

    async def recompute_dataset_landmarks(self, dataset_id: int) -> list[LandmarkJobSchema]:
        """Queue a landmark recomputation for every video of the dataset.

        Videos already queued or being recomputed are left out; an empty list when there is
        nothing to queue. The video rows stay locked until commit, as in recompute_landmarks.
        """
        video_ids = await self.video_crud.read_ids_in_dataset(dataset_id)
        videos = await self.video_crud.lock_many(video_ids)
        video_ids = [video.id for video in videos]
        busy = set(await LandmarkJobCrud(self.db).read_active_video_ids(video_ids))
        return await self._queue_recomputations([video_id for video_id in video_ids if video_id not in busy])

    async def _queue_recomputations(self, video_ids: list[int]) -> list[LandmarkJobSchema]:
        if not video_ids:
            return []
        job_crud = LandmarkJobCrud(self.db)
        jobs = await job_crud.create_many(video_ids)
        await commit_and_enqueue_many(
            self.db,
            recompute_landmarks,
            [job.id for job in jobs],
            lambda job_id, message: job_crud.update_status(
                job_id, LandmarkJobStatusEnum.error, error_message=message
            ),
        )
        return jobs

    async def delete_landmark(self, landmark_id: int, s3: S3Service) -> bool:
        keys = await self.video_crud.delete_landmark(landmark_id)
        if keys is None:
            return False
        await commit_and_delete_files(self.db, await self.video_crud.unused_files(keys), s3)
        return True

    async def create_video_import_job(
        self,
        name: str,
        filepath: str,
        description: str,
        dataset_id: int | None,
        created_by_id: int | None = None,
        **clip_fields,
    ) -> ImportVideoJobSchema:
        """created_by_id: who imports the video; the worker makes them its author."""
        job = await self.import_crud.create(
            name,
            filepath,
            description,
            dataset_id,
            created_by_id=created_by_id,
            **clip_fields,
        )
        await commit_and_enqueue(
            self.db,
            process_video,
            job.id,
            lambda message: self.import_crud.update_status(
                job.id, ImportVideoJobStatusEnum.error, error_message=message
            ),
        )

        return ImportVideoJobSchema.model_validate(job)

    async def upload_and_create_video_import_job(
        self,
        s3: S3Service,
        data: bytes,
        filename: str,
        content_type: str,
        name: str,
        description: str,
        dataset_id: int | None,
        created_by_id: int | None = None,
        **clip_fields,
    ) -> ImportVideoJobSchema:
        """Store an uploaded video (e.g. a browser recording) in S3 and queue its import."""
        s3_key = build_upload_key(dataset_id, filename)
        await asyncio.to_thread(s3.upload_bytes, data, s3_key, content_type)
        return await self.create_video_import_job(
            name, s3_key, description, dataset_id, created_by_id=created_by_id, **clip_fields
        )


async def commit_and_delete_files(db: AsyncSession, keys: list[str], s3: S3Service) -> None:
    """Commit, then remove the files from S3.

    Files go last: if this fails we only leave orphaned files, never a record without a file.
    """
    await db.commit()
    for key in keys:
        try:
            s3.delete(key)
        except Exception as exc:
            logger.warning(f"Could not delete file {key}: {exc}")


def build_upload_key(dataset_id: int | None, filename: str) -> str:
    safe_filename = re.sub(r"[^A-Za-z0-9._-]+", "-", filename).strip("-") or "video"
    folder = f"videos/dataset-{dataset_id}" if dataset_id is not None else "videos"
    return f"{folder}/{secrets.token_hex(8)}_{safe_filename}"
