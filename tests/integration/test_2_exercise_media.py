"""Wzorce ćwiczeń: administrator wgrywa plik przez backend language-learning do MinIO, a przeglądarka
pobiera go przez /media/ w nginx frontendu, także fragmentami (zapytania o zakres, jak <video>)."""
import os

import pytest

VIDEO = os.urandom(64 * 1024)  # treść nie ma znaczenia: test sprawdza zapis i serwowanie pliku


@pytest.fixture(scope="module")
def uploaded(client, admin_headers) -> dict:
    response = client.post("/api/v1/exercises/media", headers=admin_headers,
                           files={"file": ("wzorzec.mp4", VIDEO, "video/mp4")})
    assert response.status_code == 201, response.text
    return response.json()


def test_upload_returns_media_address(uploaded):
    assert uploaded["type"] == "video"
    assert uploaded["url"].startswith("/media/exercise-media/") and uploaded["url"].endswith(".mp4")


def test_uploaded_file_is_served(client, uploaded):
    response = client.get(uploaded["url"])
    assert response.status_code == 200
    assert response.headers["content-type"] == "video/mp4"
    assert response.content == VIDEO

    part = client.get(uploaded["url"], headers={"Range": "bytes=100-199"})
    assert part.status_code == 206
    assert part.content == VIDEO[100:200]


def test_media_is_read_only(client, uploaded):
    assert client.put(uploaded["url"], content=b"x").status_code == 403
    assert client.delete(uploaded["url"]).status_code == 403


def test_only_admin_uploads(client, user_headers):
    files = {"file": ("wzorzec.mp4", VIDEO, "video/mp4")}
    assert client.post("/api/v1/exercises/media", headers=user_headers, files=files).status_code == 403
    assert client.post("/api/v1/exercises/media", files=files).status_code in (401, 403)


def test_unsupported_file_is_rejected(client, admin_headers):
    response = client.post("/api/v1/exercises/media", headers=admin_headers,
                           files={"file": ("notatki.pdf", b"%PDF-1.7", "application/pdf")})
    assert response.status_code == 415
