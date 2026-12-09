from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import BigInteger, func, select

from app.models.dataset import Dataset
from app.models.landmarks import Landmark
from app.models.video import Video
from app.schemas.dataset import DatasetSchema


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
