"""Moduł models: backend LL jako pośrednik do model-service (httpx.MockTransport zamiast usługi)."""
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient

from main import app
from modules.auth.presentation.dependencies import get_current_user_id, get_current_user_role
from modules.models.infrastructure.model_service_client import ModelServiceClient
from modules.models.presentation.dependencies import get_model_service_client
from modules.users.domain.value_objects import UserRole

MODELS = [
    {"language": "pjm", "loaded": True, "num_classes": 7, "faiss_size": 200,
     "manifest": {"language": "pjm", "classes": ["do"]}},
    {"language": "asl", "loaded": False, "num_classes": 0, "faiss_size": 0, "manifest": None},
]


@pytest.fixture
def calls():
    return []


def make_client(handler, calls):
    def recorded(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return handler(request)

    return ModelServiceClient(base_url="http://model-service:5001", admin_token="tok",
                              transport=httpx.MockTransport(recorded))


@pytest.fixture
def client_for(calls):
    def build(handler, role=UserRole.ADMIN):
        app.dependency_overrides[get_current_user_id] = lambda: uuid4()
        app.dependency_overrides[get_current_user_role] = lambda: role
        app.dependency_overrides[get_model_service_client] = lambda: make_client(handler, calls)
        return TestClient(app)

    yield build
    app.dependency_overrides.clear()


def service(request: httpx.Request) -> httpx.Response:
    if request.method == "GET" and request.url.path == "/api/v1/models":
        return httpx.Response(200, json=MODELS)
    if request.method == "PUT" and request.url.path == "/api/v1/models/pjm":
        return httpx.Response(200, json=MODELS[0])
    if request.method == "POST" and request.url.path == "/api/v1/models/factory-reset":
        return httpx.Response(200, json=MODELS)
    return httpx.Response(404, json={"detail": "Not Found"})


def test_list_models_for_any_user(client_for, calls):
    response = client_for(service, role=UserRole.USER).get("/api/v1/models")
    assert response.status_code == 200
    assert [row["language"] for row in response.json()] == ["pjm", "asl"]
    assert "authorization" not in calls[0].headers


def test_replace_forwards_zip_with_token(client_for, calls):
    response = client_for(service).put("/api/v1/models/pjm",
                                       files={"package": ("pjm.zip", b"PK-zip", "application/zip")})
    assert response.status_code == 200, response.text
    assert calls[0].headers["authorization"] == "Bearer tok"
    assert b"PK-zip" in calls[0].content and b'name="package"' in calls[0].content


def test_writes_need_admin(client_for, calls):
    client = client_for(service, role=UserRole.USER)
    assert client.put("/api/v1/models/pjm", files={"package": ("pjm.zip", b"x", "application/zip")}).status_code == 403
    assert client.post("/api/v1/models/factory-reset").status_code == 403
    assert calls == []


def test_unknown_language_is_rejected(client_for, calls):
    response = client_for(service).put("/api/v1/models/bsl", files={"package": ("x.zip", b"x", "application/zip")})
    assert response.status_code == 422
    assert calls == []


def test_errors_from_model_service(client_for):
    def invalid_package(request):
        return httpx.Response(422, json={"detail": "Pakiet jest dla języka 'asl'"})

    response = client_for(invalid_package).put("/api/v1/models/pjm",
                                               files={"package": ("pjm.zip", b"x", "application/zip")})
    assert response.status_code == 422 and "asl" in response.json()["detail"]

    def wrong_token(request):
        return httpx.Response(403, json={"detail": "Nieprawidłowy token"})

    response = client_for(wrong_token).post("/api/v1/models/factory-reset")
    assert response.status_code == 502 and "MODEL_SERVICE_ADMIN_TOKEN" in response.json()["detail"]


def test_model_service_down(client_for):
    def down(request):
        raise httpx.ConnectError("connection refused")

    response = client_for(down).get("/api/v1/models")
    assert response.status_code == 502


def test_factory_reset(client_for, calls):
    response = client_for(service).post("/api/v1/models/factory-reset")
    assert response.status_code == 200
    assert calls[0].headers["authorization"] == "Bearer tok"
