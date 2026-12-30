from dataclasses import dataclass, field
from uuid import UUID

from ..domain.value_objects import SignLanguage


@dataclass(frozen=True)
class CreateUnitCommand:
    title: str
    order: int = 1
    language: SignLanguage = SignLanguage.ASL


@dataclass(frozen=True)
class UpdateUnitCommand:
    unitId: UUID
    title: str
    order: int
    language: SignLanguage | None = None  # None: bez zmiany


@dataclass(frozen=True)
class CreateLessonCommand:
    unitId: UUID
    title: str
    description: str
    order: int


@dataclass(frozen=True)
class UpdateLessonCommand:
    lessonId: UUID
    title: str
    description: str
    order: int


@dataclass(frozen=True)
class CreateMediaCommand:
    type: str
    url: str


@dataclass(frozen=True)
class CreateExerciseCommand:
    lessonId: UUID
    type: str
    difficulty: str
    points: int
    content: str
    answer: str
    instructions: str = ""
    mediaList: list[CreateMediaCommand] = field(default_factory=list)


@dataclass(frozen=True)
class UpdateExerciseCommand:
    exerciseId: UUID
    type: str
    difficulty: str
    points: int
    content: str
    answer: str
    instructions: str = ""
    mediaList: list[CreateMediaCommand] = field(default_factory=list)


@dataclass(frozen=True)
class ValidateAnswerCommand:
    exerciseId: UUID
    submittedAnswer: str
