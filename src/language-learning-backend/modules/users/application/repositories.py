from abc import ABC, abstractmethod
from typing import List
from uuid import UUID

from ..domain.entities import User
from ..domain.value_objects import Email


class UserRepository(ABC):
    """
    Repository port for User aggregate (domain collection)
    """

    @abstractmethod
    async def get_by_id(self, user_id: UUID) -> User | None:
        ...

    @abstractmethod
    async def get_all(self) -> List[User]:
        ...

    @abstractmethod
    async def get_by_email(self, email: Email) -> User | None:
        ...

    @abstractmethod
    async def get_by_username(self, username: str) -> User | None:
        ...

    @abstractmethod
    async def save(self, user: User) -> None:
        ...

    @abstractmethod
    async def delete(self, user: User) -> None:
        ...
