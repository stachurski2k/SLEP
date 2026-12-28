"""Endpoints without the lifespan (no MediaPipe): state is set by hand."""
import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import app
from tests.conftest import make_package

TOKEN = "secret-token"


class StubInference:
    device = "cpu"


@pytest.fixture
def client(registry):
    registry.replace("asl", make_package("asl", ["yes", "no"]))
    app.state.registry = registry
    app.state.settings = Settings(admin_token=TOKEN)
    app.state.inference_service = StubInference()
    return TestClient(app)


def test_models_and_classes(client):
    rows = {row["language"]: row for row in client.get("/api/v1/models").json()}
    assert rows["asl"]["loaded"] and rows["asl"]["num_classes"] == 2
    assert not rows["pjm"]["loaded"] and rows["pjm"]["manifest"] is None
    assert client.get("/api/v1/models/asl/classes").json() == ["yes", "no"]
    assert client.get("/api/v1/models/pjm/classes").status_code == 400
    assert client.get("/api/v1/models/bsl/classes").status_code == 400
    assert client.get("/api/v1/health").json()["languages"] == ["asl"]


def test_predict_needs_language(client):
    files = {"video": ("a.webm", b"x", "video/webm")}
    assert client.post("/api/v1/predict", files=files).status_code == 400
    assert client.post("/api/v1/predict?language=pjm", files=files).status_code == 400


def test_replace_needs_token(client):
    files = {"package": ("pjm.zip", make_package("pjm", ["a"]), "application/zip")}
    assert client.put("/api/v1/models/pjm", files=files).status_code == 403
    assert client.put("/api/v1/models/pjm", files=files,
                      headers={"Authorization": "Bearer wrong"}).status_code == 403
    response = client.put("/api/v1/models/pjm", files=files, headers={"Authorization": f"Bearer {TOKEN}"})
    assert response.status_code == 200, response.text
    assert response.json()["num_classes"] == 1

    bad = {"package": ("pjm.zip", make_package("pjm", ["a"], manifest_language="asl"), "application/zip")}
    response = client.put("/api/v1/models/pjm", files=bad, headers={"Authorization": f"Bearer {TOKEN}"})
    assert response.status_code == 422


def test_empty_token_disables_writes(client):
    app.state.settings = Settings(admin_token="")
    response = client.post("/api/v1/models/factory-reset", headers={"Authorization": "Bearer "})
    assert response.status_code == 403


def test_stream_without_language_is_closed(client):
    with client.websocket_connect("/api/v1/frames/stream", headers={"origin": "http://localhost:5173"}) as ws:
        assert ws.receive_json()["type"] == "error"
