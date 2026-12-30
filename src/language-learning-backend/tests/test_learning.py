from uuid import UUID, uuid4
import pytest
from fastapi.testclient import TestClient

from main import app
from modules.auth.domain.value_objects import UserRole
from modules.auth.infrastructure.security import JwtTokenService
from modules.auth.presentation.dependencies import get_current_user_id, require_admin
from modules.learning.domain.entities import Exercise, Lesson, Media, Unit
from modules.learning.domain.exceptions import (
    ExerciseNotFoundError,
    LessonNotFoundError,
    UnitNotFoundError,
)
from modules.learning.application.repositories import (
    ExerciseRepository,
    LessonRepository,
    UnitRepository,
)
from modules.learning.domain.value_objects import (
    ContentStatus,
    Difficulty,
    ExerciseType,
    MediaType,
)
from modules.learning.application.commands import (
    CreateExerciseCommand,
    CreateLessonCommand,
    CreateMediaCommand,
    CreateUnitCommand,
    ValidateAnswerCommand,
)
from modules.learning.application.services import (
    ExerciseApplicationServiceImpl,
    LessonApplicationServiceImpl,
    UnitApplicationServiceImpl,
)
from modules.learning.presentation.dependencies import (
    get_exercise_service,
    get_lesson_service,
    get_media_storage,
    get_unit_service,
)


# --- IN-MEMORY REPOSITORIES FOR TESTING ---

class InMemoryUnitRepository(UnitRepository):
    def __init__(self) -> None:
        self.items: dict[UUID, Unit] = {}

    async def get_by_id(self, unit_id: UUID) -> Unit | None:
        return self.items.get(unit_id)

    async def list_all(self) -> list[Unit]:
        units = list(self.items.values())
        return sorted(units, key=lambda u: u.order)

    async def save(self, unit: Unit) -> None:
        self.items[unit.id] = unit

    async def delete(self, unit_id: UUID) -> None:
        self.items.pop(unit_id, None)


class InMemoryLessonRepository(LessonRepository):
    def __init__(self) -> None:
        self.items: dict[UUID, Lesson] = {}

    async def get_by_id(self, lesson_id: UUID) -> Lesson | None:
        return self.items.get(lesson_id)

    async def list_by_unit(self, unit_id: UUID) -> list[Lesson]:
        lessons = [l for l in self.items.values() if l.unitId == unit_id]
        return sorted(lessons, key=lambda l: l.order)

    async def save(self, lesson: Lesson) -> None:
        self.items[lesson.id] = lesson

    async def delete(self, lesson_id: UUID) -> None:
        self.items.pop(lesson_id, None)


class InMemoryExerciseRepository(ExerciseRepository):
    def __init__(self) -> None:
        self.items: dict[UUID, Exercise] = {}

    async def get_by_id(self, exercise_id: UUID) -> Exercise | None:
        return self.items.get(exercise_id)

    async def list_by_lesson(self, lesson_id: UUID) -> list[Exercise]:
        exercises = [e for e in self.items.values() if e.lessonId == lesson_id]
        return exercises

    async def save(self, exercise: Exercise) -> None:
        self.items[exercise.id] = exercise

    async def delete(self, exercise_id: UUID) -> None:
        self.items.pop(exercise_id, None)


# --- FIXTURES ---

@pytest.fixture
def repos():
    return {
        "unit": InMemoryUnitRepository(),
        "lesson": InMemoryLessonRepository(),
        "exercise": InMemoryExerciseRepository(),
    }


@pytest.fixture
def services(repos):
    unit_svc = UnitApplicationServiceImpl(
        unit_repository=repos["unit"],
    )
    lesson_svc = LessonApplicationServiceImpl(
        lesson_repository=repos["lesson"],
        unit_repository=repos["unit"],
        exercise_repository=repos["exercise"],
    )
    exercise_svc = ExerciseApplicationServiceImpl(
        exercise_repository=repos["exercise"],
        lesson_repository=repos["lesson"],
    )
    return {
        "unit": unit_svc,
        "lesson": lesson_svc,
        "exercise": exercise_svc,
    }


@pytest.fixture
def client(services):
    original_overrides = app.dependency_overrides.copy()
    app.dependency_overrides[get_unit_service] = lambda: services["unit"]
    app.dependency_overrides[get_lesson_service] = lambda: services["lesson"]
    app.dependency_overrides[get_exercise_service] = lambda: services["exercise"]
    app.dependency_overrides[get_current_user_id] = lambda: uuid4()
    app.dependency_overrides[require_admin] = lambda: UserRole.ADMIN

    with TestClient(app) as test_client:
        yield test_client

    app.dependency_overrides.clear()
    app.dependency_overrides.update(original_overrides)


@pytest.fixture
def auth_client(services):
    original_overrides = app.dependency_overrides.copy()
    app.dependency_overrides[get_unit_service] = lambda: services["unit"]
    app.dependency_overrides[get_lesson_service] = lambda: services["lesson"]
    app.dependency_overrides[get_exercise_service] = lambda: services["exercise"]

    with TestClient(app) as test_client:
        yield test_client

    app.dependency_overrides.clear()
    app.dependency_overrides.update(original_overrides)


# --- DOMAIN TESTS ---

def test_exercise_validation_domain():
    exercise = Exercise(
        id=uuid4(),
        lessonId=uuid4(),
        type=ExerciseType.SINGLE,
        difficulty=Difficulty.BEGINNER,
        points=10,
        content="Show the sign for 'Hello'",
        answer="HELLO",
    )

    # Exact match case-insensitive with whitespace normalization
    is_correct, points = exercise.validate_answer("hello")
    assert is_correct is True
    assert points == 10

    is_correct, points = exercise.validate_answer("  hello  ")
    assert is_correct is True
    assert points == 10

    is_correct, points = exercise.validate_answer("goodbye")
    assert is_correct is False
    assert points == 0

    sentence_exercise = Exercise(
        id=uuid4(),
        lessonId=uuid4(),
        type=ExerciseType.SENTENCE,
        difficulty=Difficulty.INTERMEDIATE,
        points=20,
        content="Sign the sentence: 'Good morning friend'",
        answer="good morning friend",
    )
    is_correct, points = sentence_exercise.validate_answer("Good Morning Friend")
    assert is_correct is True
    assert points == 20

    is_correct, points = sentence_exercise.validate_answer("good night friend")
    assert is_correct is False
    assert points == 0


def test_unit_and_lesson_order_domain():
    unit = Unit(
        id=uuid4(),
        title="Unit 1",
        order=1,
    )
    assert unit.order == 1
    unit.reorder(2)
    assert unit.order == 2

    lesson = Lesson(
        id=uuid4(),
        unitId=unit.id,
        title="Lesson 1",
        description="Description",
        order=1,
        status=ContentStatus.DRAFT,
    )
    assert lesson.status == ContentStatus.DRAFT
    lesson.publish()
    assert lesson.status == ContentStatus.PUBLISHED


# --- APPLICATION SERVICE TESTS ---

@pytest.mark.asyncio
async def test_full_learning_flow_services(services):
    # 1. Create unit
    unit_dto = await services["unit"].createUnit(
        CreateUnitCommand(
            title="Unit 1: Alphabet & Greetings",
            order=1,
        )
    )
    assert unit_dto.title == "Unit 1: Alphabet & Greetings"
    assert unit_dto.order == 1

    # 2. Create lesson
    lesson_dto = await services["lesson"].createLesson(
        CreateLessonCommand(
            unitId=unit_dto.id,
            title="Lesson 1: Hello & Goodbye",
            description="First signs",
            order=1,
        )
    )
    assert lesson_dto.unitId == unit_dto.id

    # 3. Create exercise
    exercise_dto = await services["exercise"].createExercise(
        CreateExerciseCommand(
            lessonId=lesson_dto.id,
            type="single",
            difficulty="beginner",
            points=10,
            content="Perform sign: Hello",
            answer="hello",
            mediaList=[
                CreateMediaCommand(
                    type="video",
                    url="https://s3.example.com/videos/hello.mp4",
                )
            ],
        )
    )
    assert exercise_dto.content == "Perform sign: Hello"
    assert exercise_dto.answer == "hello"
    assert len(exercise_dto.media) == 1
    assert exercise_dto.media[0].url == "https://s3.example.com/videos/hello.mp4"

    # 4. Public exercise query (answer MUST NOT be present)
    pub_dto = await services["exercise"].getExercisePublic(exercise_dto.id)
    assert pub_dto is not None
    assert pub_dto.id == exercise_dto.id
    assert pub_dto.content == "Perform sign: Hello"
    assert not hasattr(pub_dto, "answer")

    # 5. Validate answer
    val_correct = await services["exercise"].validateAnswer(
        ValidateAnswerCommand(exerciseId=exercise_dto.id, submittedAnswer="HELLO")
    )
    assert val_correct.isCorrect is True
    assert "Well done" in val_correct.feedback
    assert val_correct.earnedPoints == 10

    val_wrong = await services["exercise"].validateAnswer(
        ValidateAnswerCommand(exerciseId=exercise_dto.id, submittedAnswer="goodbye")
    )
    assert val_wrong.isCorrect is False
    assert val_wrong.earnedPoints == 0
    assert "did not match" in val_wrong.feedback


# --- FASTAPI ENDPOINT TESTS ---

def test_api_unit_and_exercise_endpoints(client):
    # 1. Create unit
    res = client.post(
        "/api/v1/units",
        json={
            "title": "Moduł 1: Podstawy PJM",
            "order": 1,
        },
    )
    assert res.status_code == 201, res.text
    unit_data = res.json()
    unit_id = unit_data["id"]
    assert unit_data["title"] == "Moduł 1: Podstawy PJM"

    # 2. List units
    res = client.get("/api/v1/units")
    assert res.status_code == 200, res.text
    units = res.json()
    assert len(units) >= 1

    # 3. Create lesson
    res = client.post(
        f"/api/v1/lessons/for-unit/{unit_id}",
        json={
            "title": "Lekcja 1: Powitanie",
            "description": "Nauka gestu cześć",
            "order": 1,
        },
    )
    assert res.status_code == 201, res.text
    lesson_data = res.json()
    lesson_id = lesson_data["id"]

    # 4. Create exercise
    res = client.post(
        f"/api/v1/exercises/for-lesson/{lesson_id}",
        json={
            "type": "single",
            "difficulty": "beginner",
            "points": 10,
            "content": "Pokaż znak: Cześć",
            "answer": "cześć",
            "media": [
                {
                    "type": "video",
                    "url": "https://storage.slep.local/videos/czesc.mp4",
                }
            ],
        },
    )
    assert res.status_code == 201, res.text
    ex_data = res.json()
    ex_id = ex_data["id"]
    # Admin creation returns answer
    assert ex_data["answer"] == "cześć"

    # 5. Public GET endpoint MUST NOT expose answer
    res = client.get(f"/api/v1/exercises/{ex_id}")
    assert res.status_code == 200, res.text
    pub_data = res.json()
    assert "answer" not in pub_data
    assert pub_data["content"] == "Pokaż znak: Cześć"

    # 6. Admin GET full endpoint DOES expose answer
    res = client.get(f"/api/v1/exercises/{ex_id}/full")
    assert res.status_code == 200, res.text
    admin_data = res.json()
    assert admin_data["answer"] == "cześć"

    # 6b. Admin GET full exercises by lesson endpoint
    res = client.get(f"/api/v1/exercises/by-lesson/{lesson_id}/full")
    assert res.status_code == 200, res.text
    admin_exercises = res.json()
    assert len(admin_exercises) >= 1
    assert admin_exercises[0]["answer"] == "cześć"

    # 7. Validate exercise instant feedback
    res = client.post(
        f"/api/v1/exercises/{ex_id}/validate",
        json={"submittedAnswer": "cześć"},
    )
    assert res.status_code == 200, res.text
    val_data = res.json()
    assert val_data["isCorrect"] is True
    assert "expectedAnswer" not in val_data
    assert val_data["earnedPoints"] == 10

    # Wrong answer
    res = client.post(
        f"/api/v1/exercises/{ex_id}/validate",
        json={"submittedAnswer": "do widzenia"},
    )
    assert res.status_code == 200, res.text
    val_data = res.json()
    assert val_data["isCorrect"] is False
    assert val_data["earnedPoints"] == 0
    # Zła odpowiedź nie zdradza poprawnej.
    assert "cześć" not in res.text

    # 8. Update exercise with updated media list
    res = client.put(
        f"/api/v1/exercises/{ex_id}",
        json={
            "type": "single",
            "difficulty": "intermediate",
            "points": 20,
            "content": "Pokaż znak: Cześć (dokładniej)",
            "answer": "cześć",
            "media": [
                {
                    "type": "image",
                    "url": "https://storage.slep.local/images/czesc_updated.png",
                }
            ],
        },
    )
    assert res.status_code == 200, res.text
    updated_ex = res.json()
    assert updated_ex["points"] == 20
    assert len(updated_ex["media"]) == 1
    assert updated_ex["media"][0]["type"] == "image"
    assert updated_ex["media"][0]["url"] == "https://storage.slep.local/images/czesc_updated.png"


def test_learning_endpoints_authorization(auth_client):
    token_service = JwtTokenService()
    user_token = token_service.create_access_token(
        user_id=uuid4(),
        email="student@slep.local",
        role=UserRole.USER.value,
    )
    admin_token = token_service.create_access_token(
        user_id=uuid4(),
        email="admin@slep.local",
        role=UserRole.ADMIN.value,
    )
    user_headers = {"Authorization": f"Bearer {user_token}"}
    admin_headers = {"Authorization": f"Bearer {admin_token}"}

    # Unauthenticated requests are rejected
    assert auth_client.get("/api/v1/units").status_code in (401, 403)
    assert auth_client.post(
        "/api/v1/units", json={"title": "Unit", "order": 1}
    ).status_code in (401, 403)

    # Admin can create unit, lesson, and exercise
    unit_res = auth_client.post(
        "/api/v1/units",
        json={"title": "Unit 1", "order": 1},
        headers=admin_headers,
    )
    assert unit_res.status_code == 201
    unit_id = unit_res.json()["id"]

    lesson_res = auth_client.post(
        f"/api/v1/lessons/for-unit/{unit_id}",
        json={"title": "Lesson 1", "description": "Desc", "order": 1},
        headers=admin_headers,
    )
    assert lesson_res.status_code == 201
    lesson_id = lesson_res.json()["id"]

    ex_res = auth_client.post(
        f"/api/v1/exercises/for-lesson/{lesson_id}",
        json={
            "type": "single",
            "difficulty": "beginner",
            "points": 10,
            "content": "Sign Hello",
            "answer": "hello",
            "media": [],
        },
        headers=admin_headers,
    )
    assert ex_res.status_code == 201
    ex_id = ex_res.json()["id"]

    # Regular authenticated user can read student endpoints and validate answers
    assert auth_client.get("/api/v1/units", headers=user_headers).status_code == 200
    assert auth_client.get(f"/api/v1/units/{unit_id}", headers=user_headers).status_code == 200
    assert auth_client.get(f"/api/v1/lessons/by-unit/{unit_id}", headers=user_headers).status_code == 200
    assert auth_client.get(f"/api/v1/lessons/{lesson_id}", headers=user_headers).status_code == 200
    assert auth_client.get(f"/api/v1/exercises/by-lesson/{lesson_id}", headers=user_headers).status_code == 200
    assert auth_client.get(f"/api/v1/exercises/{ex_id}", headers=user_headers).status_code == 200
    assert auth_client.post(
        f"/api/v1/exercises/{ex_id}/validate",
        json={"submittedAnswer": "hello"},
        headers=user_headers,
    ).status_code == 200

    # Regular user is forbidden from admin mutations and full-answer endpoints
    assert auth_client.post(
        "/api/v1/units", json={"title": "Hack", "order": 2}, headers=user_headers
    ).status_code == 403
    assert auth_client.put(
        f"/api/v1/units/{unit_id}", json={"title": "Hack", "order": 1}, headers=user_headers
    ).status_code == 403
    assert auth_client.delete(
        f"/api/v1/units/{unit_id}", headers=user_headers
    ).status_code == 403
    assert auth_client.post(
        f"/api/v1/lessons/{lesson_id}/publish", headers=user_headers
    ).status_code == 403
    assert auth_client.get(
        f"/api/v1/exercises/{ex_id}/full", headers=user_headers
    ).status_code == 403
    assert auth_client.get(
        f"/api/v1/exercises/by-lesson/{lesson_id}/full", headers=user_headers
    ).status_code == 403
    assert auth_client.delete(
        f"/api/v1/exercises/{ex_id}", headers=user_headers
    ).status_code == 403

    # Admin can access full-answer and publish endpoints
    assert auth_client.get(f"/api/v1/exercises/{ex_id}/full", headers=admin_headers).status_code == 200
    assert auth_client.get(f"/api/v1/exercises/by-lesson/{lesson_id}/full", headers=admin_headers).status_code == 200
    assert auth_client.post(f"/api/v1/lessons/{lesson_id}/publish", headers=admin_headers).status_code == 200


def test_api_unit_language(client):
    res = client.post("/api/v1/units", json={"title": "Bez języka", "order": 1})
    assert res.status_code == 201, res.text
    assert res.json()["language"] == "asl"

    res = client.post("/api/v1/units", json={"title": "PJM", "order": 2, "language": "pjm"})
    assert res.status_code == 201, res.text
    unit_id = res.json()["id"]
    assert res.json()["language"] == "pjm"

    res = client.put(f"/api/v1/units/{unit_id}", json={"title": "PJM 2", "order": 2})
    assert res.json()["language"] == "pjm"
    res = client.put(f"/api/v1/units/{unit_id}", json={"title": "PJM 2", "order": 2, "language": "asl"})
    assert res.json()["language"] == "asl"
    assert client.get(f"/api/v1/units/{unit_id}").json()["language"] == "asl"

    res = client.post("/api/v1/units", json={"title": "BSL", "order": 3, "language": "bsl"})
    assert res.status_code == 422


def test_api_exercise_instructions(client):
    """Opis wykonania znaku trafia do ucznia (także w szczegółach lekcji), a odpowiedź nadal nie."""
    unit_id = client.post("/api/v1/units", json={"title": "PJM", "order": 1, "language": "pjm"}).json()["id"]
    lesson_id = client.post(
        f"/api/v1/lessons/for-unit/{unit_id}", json={"title": "Powitania", "description": "", "order": 1}
    ).json()["id"]

    exercise = {"type": "single", "difficulty": "beginner", "points": 10, "content": "Pokaż znak: dzień",
                "answer": "dzień", "media": []}
    res = client.post(f"/api/v1/exercises/for-lesson/{lesson_id}", json=exercise)
    assert res.status_code == 201, res.text
    ex_id = res.json()["id"]
    assert res.json()["instructions"] == ""

    instructions = "Dłoń płaska, przesuń ją łukiem od lewej do prawej."
    res = client.put(f"/api/v1/exercises/{ex_id}", json={**exercise, "instructions": f"  {instructions}  "})
    assert res.status_code == 200, res.text
    assert res.json()["instructions"] == instructions

    public = client.get(f"/api/v1/exercises/{ex_id}").json()
    assert public["instructions"] == instructions
    assert "answer" not in public

    details = client.get(f"/api/v1/lessons/{lesson_id}").json()
    assert details["exercises"][0]["instructions"] == instructions
    assert "answer" not in details["exercises"][0]

    res = client.put(f"/api/v1/exercises/{ex_id}", json={**exercise, "instructions": "x" * 1001})
    assert res.status_code == 422


class FakeMediaStorage:
    """Magazyn w pamięci zamiast MinIO: zapamiętuje zapisane pliki."""

    def __init__(self):
        self.saved = []

    def save(self, data: bytes, content_type: str, extension: str) -> str:
        self.saved.append((data, content_type, extension))
        return f"/media/exercise-media/{len(self.saved)}.{extension}"


@pytest.fixture
def media_storage():
    storage = FakeMediaStorage()
    app.dependency_overrides[get_media_storage] = lambda: storage
    yield storage
    app.dependency_overrides.pop(get_media_storage, None)


def test_api_upload_exercise_media(client, media_storage):
    res = client.post("/api/v1/exercises/media", files={"file": ("dzien.mp4", b"\x00\x00\x00\x18ftypmp42", "video/mp4")})
    assert res.status_code == 201, res.text
    assert res.json() == {"type": "video", "url": "/media/exercise-media/1.mp4"}
    assert media_storage.saved == [(b"\x00\x00\x00\x18ftypmp42", "video/mp4", "mp4")]

    res = client.post("/api/v1/exercises/media", files={"file": ("wzor.jpg", b"\xff\xd8\xff", "image/jpeg")})
    assert res.json() == {"type": "image", "url": "/media/exercise-media/2.jpg"}

    res = client.post("/api/v1/exercises/media", files={"file": ("notatki.pdf", b"%PDF", "application/pdf")})
    assert res.status_code == 415
    res = client.post("/api/v1/exercises/media", files={"file": ("pusty.mp4", b"", "video/mp4")})
    assert res.status_code == 422
    assert len(media_storage.saved) == 2


def test_api_upload_exercise_media_too_large(client, media_storage, monkeypatch):
    from modules.learning.presentation.controllers import exercise as exercise_controller

    monkeypatch.setattr(exercise_controller, "MAX_MEDIA_BYTES", 4)
    res = client.post("/api/v1/exercises/media", files={"file": ("duzy.mp4", b"12345", "video/mp4")})
    assert res.status_code == 413
    assert media_storage.saved == []


def test_api_upload_exercise_media_admin_only(auth_client, media_storage):
    user_token = JwtTokenService().create_access_token(
        user_id=uuid4(), email="student@slep.local", role=UserRole.USER.value
    )
    files = {"file": ("dzien.mp4", b"data", "video/mp4")}
    assert auth_client.post("/api/v1/exercises/media", files=files).status_code in (401, 403)
    res = auth_client.post(
        "/api/v1/exercises/media", files=files, headers={"Authorization": f"Bearer {user_token}"}
    )
    assert res.status_code == 403
    assert media_storage.saved == []
