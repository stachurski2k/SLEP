from copy import deepcopy
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from modules.auth.presentation.dependencies import get_current_user_id
from modules.users.application.commands import EnsureUserAccountCommand
from modules.users.application.services import UserApplicationServiceImpl
from modules.users.domain.entities import Preferences, User, UserProfile
from modules.users.domain.repositories import UserRepository
from modules.users.domain.value_objects import Email, Theme, UserRole
from modules.users.presentation.controllers import user_router
from modules.users.presentation.dependencies import get_user_service
from shared.database import get_db


@pytest.fixture
def repository():
    users = {}
    repository = AsyncMock(spec=UserRepository)
    repository.get_by_id.side_effect = lambda user_id: deepcopy(users.get(user_id))
    repository.get_by_email.side_effect = lambda email: next(
        (deepcopy(user) for user in users.values() if user.email == str(email)), None
    )

    async def save(user):
        users[user.id] = deepcopy(user)

    repository.save.side_effect = save
    return repository


@pytest.fixture
def identity():
    return EnsureUserAccountCommand(
        userId=uuid4(),
        email="learner@example.com",
        role="user",
        createdAt=datetime.now(timezone.utc),
    )


@pytest.mark.asyncio
async def test_provision_existing_login_once(repository, identity):
    service = UserApplicationServiceImpl(repository)
    first = await service.ensureAccount(identity)
    second = await service.ensureAccount(identity)

    assert first.id == second.id == identity.userId
    assert first.email == identity.email
    assert first.displayName == "learner"
    assert first.country is None
    assert first.theme == "dark"
    assert first.notificationsEnabled is False
    assert first.dailyGoal == 50
    assert len(first.username) <= 50
    repository.save.assert_awaited_once()


@pytest.mark.asyncio
async def test_existing_profile_and_preferences_survive_linking(repository, identity):
    legacy = User(
        id=uuid4(),
        email=identity.email,
        username="existing_learner",
        role=UserRole.ADMIN,
        createdAt=identity.createdAt,
        profile=UserProfile(displayName="Existing name", country="PL"),
        preferences=Preferences(notificationsEnabled=True, theme=Theme.LIGHT, dailyGoal=100),
    )
    await repository.save(legacy)
    service = UserApplicationServiceImpl(repository)
    account = await service.ensureAccount(identity)

    assert account.id == legacy.id
    assert account.role == "user"  # Role follows the authenticated credentials.
    assert account.displayName == "Existing name"
    assert account.country == "PL"
    assert account.theme == "light"
    assert account.dailyGoal == 100
    assert account.notificationsEnabled is True
    assert await repository.get_by_email(Email(identity.email)) is not None


@pytest.fixture
def client(repository, identity):
    app = FastAPI()
    app.include_router(user_router, prefix="/api/v1")
    service = UserApplicationServiceImpl(repository)
    result = Mock()
    result.scalar_one_or_none.return_value = SimpleNamespace(
        id=identity.userId,
        email=identity.email,
        role=identity.role,
        created_at=identity.createdAt,
    )
    db = SimpleNamespace(execute=AsyncMock(return_value=result))

    async def fake_db():
        yield db

    app.dependency_overrides[get_current_user_id] = lambda: identity.userId
    app.dependency_overrides[get_user_service] = lambda: service
    app.dependency_overrides[get_db] = fake_db
    with TestClient(app) as client:
        yield client


def settings_payload(**updates):
    return {
        "displayName": "New name",
        "country": "pl",
        "theme": "light",
        "notificationsEnabled": True,
        "dailyGoal": 120,
        **updates,
    }


def test_settings_round_trip_and_clear_country(client, identity):
    response = client.get("/api/v1/users/me")
    assert response.status_code == 200
    assert response.json()["id"] == str(identity.userId)

    updated = client.put("/api/v1/users/me", json=settings_payload(displayName="  New name  "))
    assert updated.status_code == 200
    assert updated.json()["displayName"] == "New name"
    assert updated.json()["country"] == "PL"
    assert updated.json()["theme"] == "light"
    assert updated.json()["dailyGoal"] == 120
    assert updated.json()["notificationsEnabled"] is True
    assert client.get("/api/v1/users/me").json() == updated.json()

    cleared = client.put("/api/v1/users/me", json=settings_payload(country=""))
    assert cleared.status_code == 200
    assert cleared.json()["country"] is None


@pytest.mark.parametrize("updates", [
    {"displayName": "  "},
    {"displayName": "x" * 101},
    {"country": "Poland"},
    {"theme": "system"},
    {"dailyGoal": -1},
    {"dailyGoal": 1.5},
    {"dailyGoal": 2147483648},
    {"userId": str(uuid4())},
    {"role": "admin"},
])
def test_invalid_settings_are_rejected_without_changing_preferences(client, updates):
    before = client.get("/api/v1/users/me").json()
    response = client.put("/api/v1/users/me", json=settings_payload(**updates))
    assert response.status_code == 422
    assert client.get("/api/v1/users/me").json() == before


@pytest.mark.parametrize("path,body", [
    ("profile", {"displayName": "Changed", "country": "PL"}),
    ("preferences", {"theme": "dark", "dailyGoal": 1}),
])
def test_user_cannot_edit_other_accounts_through_old_routes(client, path, body):
    response = client.put(f"/api/v1/users/{uuid4()}/{path}", json=body)
    assert response.status_code == 403


def test_user_cannot_read_other_accounts(client):
    assert client.get(f"/api/v1/users/{uuid4()}").status_code == 403


@pytest.mark.parametrize("method", ["get", "put"])
def test_settings_require_login(method):
    app = FastAPI()
    app.include_router(user_router, prefix="/api/v1")
    with TestClient(app) as client:
        response = client.request(method, "/api/v1/users/me", json=settings_payload())
    assert response.status_code in (401, 403)


def test_removed_account_cannot_provision_settings(client):
    async def missing_account_db():
        result = Mock()
        result.scalar_one_or_none.return_value = None
        yield SimpleNamespace(execute=AsyncMock(return_value=result))

    client.app.dependency_overrides[get_db] = missing_account_db
    assert client.get("/api/v1/users/me").status_code == 401
