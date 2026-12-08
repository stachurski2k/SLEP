from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from app.models.dataset import Dataset
from app.schemas.dataset import DatasetSchema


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
        result = await self.db.execute(
            select(Dataset)
            .offset(page * limit)
            .limit(limit)
        )
        return [DatasetSchema.model_validate(row) for row in result.scalars().all()]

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
