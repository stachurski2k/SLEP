from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import BigInteger, func, select

from app.models.clip import Clip
from app.models.dataset import Dataset
from app.models.gesture_class import GestureClass
from app.models.landmarks import Landmark
from app.models.video import Video
from app.schemas.dataset import ClassClipCountSchema, DatasetSchema, DatasetStatsSchema


def _sum_known(*sizes: int | None) -> int | None:
    """Sum of the known sizes; None when none is known."""
    known = [size for size in sizes if size is not None]
    return sum(known) if known else None


class DatasetCrud:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def create(self, name: str, description: str, created_by_id: int | None = None) -> DatasetSchema:
        dataset = Dataset(name=name, description=description, created_by_id=created_by_id)
        self.db.add(dataset)
        await self.db.flush()
        await self.db.refresh(dataset)
        return DatasetSchema.model_validate(dataset)

    async def name_taken(self, name: str, exclude_id: int | None = None) -> bool:
        """Whether another dataset has this name (ignoring case and surrounding spaces)."""
        query = select(Dataset.id).where(func.lower(func.trim(Dataset.name)) == name.strip().lower())
        if exclude_id is not None:
            query = query.where(Dataset.id != exclude_id)
        return await self.db.scalar(query.limit(1)) is not None

    async def read(self, dataset_id: int) -> DatasetSchema | None:
        result = await self.db.get(Dataset, dataset_id)
        if not result:
            return None
        return DatasetSchema.model_validate(result)

    async def read_list(self, page: int = 0, limit: int = 100) -> list[DatasetSchema]:
        """With the bytes of the dataset's measured videos and landmark files (unmeasured count as 0)."""
        videos_size = (
            select(func.sum(Video.size_bytes).cast(BigInteger))
            .where(Video.dataset_id == Dataset.id)
            .scalar_subquery()
        )
        landmarks_size = (
            select(func.sum(Landmark.size_bytes).cast(BigInteger))
            .join(Video, Video.id == Landmark.video_id)
            .where(Video.dataset_id == Dataset.id)
            .scalar_subquery()
        )
        result = await self.db.execute(
            select(Dataset, videos_size, landmarks_size)
            .offset(page * limit)
            .limit(limit)
        )
        return [
            DatasetSchema.model_validate(dataset).model_copy(
                update={"size_bytes": _sum_known(videos, landmarks)}
            )
            for dataset, videos, landmarks in result.all()
        ]

    async def read_stats(self, dataset_id: int) -> DatasetStatsSchema:
        """Videos, clips per gesture class and the storage of the dataset."""
        in_dataset = Video.dataset_id == dataset_id
        videos_count = await self.db.scalar(select(func.count(Video.id)).where(in_dataset))
        has_clips = select(Clip.id).where(Clip.video_id == Video.id).exists()
        videos_without_clips = await self.db.scalar(
            select(func.count(Video.id)).where(in_dataset, ~has_clips)
        )
        unmeasured_videos = await self.db.scalar(
            select(func.count(Video.id)).where(in_dataset, Video.size_bytes.is_(None))
        )
        videos_size = await self.db.scalar(
            select(func.sum(Video.size_bytes).cast(BigInteger)).where(in_dataset)
        )
        landmarks_size = await self.db.scalar(
            select(func.sum(Landmark.size_bytes).cast(BigInteger))
            .join(Video, Video.id == Landmark.video_id)
            .where(in_dataset)
        )
        clips_count = func.count(Clip.id)
        rows = await self.db.execute(
            select(GestureClass.id, GestureClass.name, clips_count)
            .join(Clip, Clip.gesture_class_id == GestureClass.id)
            .join(Video, Video.id == Clip.video_id)
            .where(in_dataset)
            .group_by(GestureClass.id, GestureClass.name)
            .order_by(clips_count, GestureClass.name)
        )
        classes = [
            ClassClipCountSchema(id=class_id, name=name, clips_count=count)
            for class_id, name, count in rows.all()
        ]
        return DatasetStatsSchema(
            videos_count=videos_count,
            clips_count=sum(item.clips_count for item in classes),
            videos_without_clips_count=videos_without_clips,
            size_bytes=_sum_known(videos_size, landmarks_size),
            unmeasured_videos_count=unmeasured_videos,
            classes=classes,
        )

    async def update(self, dataset_id: int, name: str, description: str) -> DatasetSchema | None:
        dataset = await self.db.get(Dataset, dataset_id)
        if not dataset:
            return None
        dataset.name = name
        dataset.description = description
        await self.db.flush()
        await self.db.refresh(dataset)
        return DatasetSchema.model_validate(dataset)

    async def lock(self, dataset_id: int) -> Dataset | None:
        """Read the dataset and lock its row until commit.

        Creating an export of this dataset waits for the lock (its foreign key needs the row), so
        nobody can start an export while the dataset is being deleted.
        """
        result = await self.db.execute(
            select(Dataset).where(Dataset.id == dataset_id).with_for_update()
        )
        return result.scalar_one_or_none()

    async def delete(self, dataset_id: int) -> bool:
        dataset = await self.db.get(Dataset, dataset_id)
        if not dataset:
            return False
        await self.db.delete(dataset)
        await self.db.flush()
        return True
