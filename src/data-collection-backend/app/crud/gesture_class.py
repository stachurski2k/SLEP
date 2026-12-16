from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import func, select
from app.models.gesture_class import GestureClass
from app.schemas.gesture_class import GestureClassSchema


class GestureClassCrud:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def create(self, name: str) -> GestureClassSchema:
        gesture_class = GestureClass(name=name)
        self.db.add(gesture_class)
        await self.db.flush()
        await self.db.refresh(gesture_class)
        return GestureClassSchema.model_validate(gesture_class)

    async def read(self, gesture_class_id: int) -> GestureClassSchema | None:
        result = await self.db.get(GestureClass, gesture_class_id)
        if not result:
            return None
        return GestureClassSchema.model_validate(result)

    async def read_list(self, page: int = 0, limit: int = 100) -> list[GestureClassSchema]:
        result = await self.db.execute(
            select(GestureClass)
            .offset(page * limit)
            .limit(limit)
        )
        return [GestureClassSchema.model_validate(row) for row in result.scalars().all()]

    async def update(self, gesture_class_id: int, name: str) -> GestureClassSchema | None:
        gesture_class = await self.db.get(GestureClass, gesture_class_id)
        if not gesture_class:
            return None
        gesture_class.name = name
        await self.db.flush()
        await self.db.refresh(gesture_class)
        return GestureClassSchema.model_validate(gesture_class)

    async def delete(self, gesture_class_id: int) -> bool:
        gesture_class = await self.db.get(GestureClass, gesture_class_id)
        if not gesture_class:
            return False
        await self.db.delete(gesture_class)
        await self.db.flush()
        return True

    async def get_or_create_many(self, names: list[str]) -> tuple[dict[str, int], int]:
        """Ids of the gesture classes with these names, matched ignoring case and surrounding
        spaces (the oldest when several match), creating the missing ones.

        Returns the ids by lower-case name and how many classes were created.
        """
        wanted: dict[str, str] = {}
        for name in names:  # the first spelling of a name names a new class
            wanted.setdefault(name.strip().lower(), name.strip())
        result = await self.db.execute(
            select(GestureClass.id, GestureClass.name)
            .where(func.lower(func.trim(GestureClass.name)).in_(list(wanted)))
            .order_by(GestureClass.id)
        )
        ids: dict[str, int] = {}
        for class_id, name in result.all():
            ids.setdefault(name.strip().lower(), class_id)
        missing = [key for key in wanted if key not in ids]
        for key in missing:
            ids[key] = (await self.create(wanted[key])).id
        return ids, len(missing)
