import asyncio
import re
import secrets

from sqlalchemy.ext.asyncio import AsyncSession

from app.crud.import_video_job import ImportVideoJobCrud
from app.crud.video import VideoCrud
from app.models.import_video_job import ImportVideoJobStatusEnum
from app.schemas.import_video_job import ImportVideoJobSchema
from app.schemas.video import VideoSchema, VideoSummarySchema
from app.services.s3 import S3Service
from app.services.task_queue import commit_and_enqueue
from app.workers.tasks import process_video


class VideoService:
    def __init__(self, db: AsyncSession):
        self.db = db
        self.import_crud = ImportVideoJobCrud(db)
        self.video_crud = VideoCrud(db)

    async def create_video_import_job(
        self,
        name: str,
        filepath: str,
        description: str,
        dataset_id: int | None,
        **clip_fields,
    ) -> ImportVideoJobSchema:

        job = await self.import_crud.create(
            name,
            filepath,
            description,
            dataset_id,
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
        **clip_fields,
    ) -> ImportVideoJobSchema:
        """Store an uploaded video (e.g. a browser recording) in S3 and queue its import."""
        s3_key = build_upload_key(dataset_id, filename)
        await asyncio.to_thread(s3.upload_bytes, data, s3_key, content_type)
        return await self.create_video_import_job(name, s3_key, description, dataset_id, **clip_fields)


def build_upload_key(dataset_id: int | None, filename: str) -> str:
    safe_filename = re.sub(r"[^A-Za-z0-9._-]+", "-", filename).strip("-") or "video"
    folder = f"videos/dataset-{dataset_id}" if dataset_id is not None else "videos"
    return f"{folder}/{secrets.token_hex(8)}_{safe_filename}"
