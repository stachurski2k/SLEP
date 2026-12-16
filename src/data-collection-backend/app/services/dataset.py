from sqlalchemy.ext.asyncio import AsyncSession

from app.crud.dataset import DatasetCrud
from app.crud.export_dataset_job import ExportDatasetJobCrud
from app.crud.import_dataset_job import ImportDatasetJobCrud
from app.crud.video import VideoCrud
from app.services.s3 import S3Service
from app.models.import_dataset_job import ImportDatasetJobStatusEnum
from app.schemas.import_dataset_job import ImportDatasetJobSchema
from app.services.task_queue import commit_and_enqueue
from app.services.video import VideosNotFoundError, commit_and_delete_files
from app.workers.tasks import import_dataset_archive


class DatasetNotFoundError(Exception):
    pass


class DatasetConflictError(Exception):
    """The operation conflicts with the dataset's state (e.g. it is being exported)."""



class DatasetService:
    def __init__(self, db: AsyncSession):
        self.db = db
        self.crud = DatasetCrud(db)
        self.export_crud = ExportDatasetJobCrud(db)
        self.video_crud = VideoCrud(db)

    async def delete_dataset(self, dataset_id: int, delete_videos: bool, s3: S3Service) -> None:
        """Delete the dataset.

        Its videos are deleted too (with clips, landmarks and files) when delete_videos is set;
        otherwise they stay without a dataset. Finished exports stay (the database clears their
        dataset reference), failed ones are deleted. A dataset that is being exported cannot be
        deleted.
        """
        if not await self.crud.lock(dataset_id):
            raise DatasetNotFoundError()
        unfinished = await self.export_crud.count_unfinished_for_dataset(dataset_id)
        if unfinished:
            raise DatasetConflictError(
                f"The dataset has {unfinished} export(s) in progress. Try again when they finish."
            )

        keys: list[str] = []
        if delete_videos:
            for video_id in await self.video_crud.read_ids_in_dataset(dataset_id):
                keys += await self.video_crud.delete(video_id) or []

        await self.export_crud.delete_failed_for_dataset(dataset_id)
        await self.crud.delete(dataset_id)
        # Checked once all records are gone, so a file shared by two deleted videos is removed too.
        await commit_and_delete_files(self.db, await self.video_crud.unused_files(keys), s3)

    async def assign_videos(self, dataset_id: int, video_ids: list[int]) -> None:
        """Add videos without a dataset to the dataset.

        Videos already in this dataset are skipped; videos of another dataset are refused, because
        moving videos between datasets is not supported.
        """
        if not await self.crud.lock(dataset_id):
            raise DatasetNotFoundError()
        video_ids = list(dict.fromkeys(video_ids))
        videos = await self.video_crud.lock_many(video_ids)
        missing = sorted(set(video_ids) - {video.id for video in videos})
        if missing:
            raise VideosNotFoundError(f"Videos not found: {missing}")
        in_other = [video.id for video in videos if video.dataset_id not in (None, dataset_id)]
        if in_other:
            raise DatasetConflictError(
                f"Videos {in_other} already belong to another dataset; moving videos is not supported"
            )
        for video in videos:
            video.dataset_id = dataset_id
        await self.db.flush()

    async def create_import_job(
        self,
        archive_filepath: str,
        archive_name: str,
        dataset_name: str,
        dataset_description: str,
        created_by_id: int | None = None,
    ) -> ImportDatasetJobSchema:
        """Queue the import of an uploaded dataset archive (the worker creates the dataset)."""
        crud = ImportDatasetJobCrud(self.db)
        job = await crud.create(
            archive_filepath, archive_name, dataset_name, dataset_description, created_by_id
        )
        await commit_and_enqueue(
            self.db,
            import_dataset_archive,
            job.id,
            lambda message: crud.update_status(
                job.id, ImportDatasetJobStatusEnum.error, error_message=message
            ),
        )
        return job
