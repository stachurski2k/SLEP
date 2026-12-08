from sqlalchemy.ext.asyncio import AsyncSession

from app.crud.dataset import DatasetCrud
from app.crud.export_dataset_job import ExportDatasetJobCrud
from app.crud.video import VideoCrud
from app.services.s3 import S3Service
from app.services.video import commit_and_delete_files


class DatasetNotFoundError(Exception):
    pass


class DatasetConflictError(Exception):
    """The dataset cannot be deleted right now (e.g. it is being exported)."""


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
