"""Accounts, roles and who added or owns records, against a real Postgres.

Needs an empty, migrated database like tests/test_entity_deletes.py (skipped without
TEST_DATABASE_URL). Runs with real tokens: the logged-in administrator override of conftest.py is
off here.
"""
import os

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.dependencies import get_db, get_s3
from app.main import app
from app.services import export_dataset, video

DATABASE_URL = os.environ.get("TEST_DATABASE_URL")

pytestmark = [
    pytest.mark.real_auth,
    pytest.mark.skipif(not DATABASE_URL, reason="TEST_DATABASE_URL is not set"),
]


@pytest.fixture
def sync_db():
    engine = create_engine(DATABASE_URL)
    with engine.begin() as conn:
        # CASCADE also empties every table that points to an account.
        conn.execute(text("TRUNCATE dc_users, gesture_classes, gesture_types RESTART IDENTITY CASCADE"))
        conn.execute(text("INSERT INTO gesture_classes (name) VALUES ('A')"))
        conn.execute(text("INSERT INTO gesture_types (name) VALUES ('T')"))
    yield engine
    engine.dispose()


@pytest.fixture
def client(sync_db, monkeypatch):
    async_engine = create_async_engine(
        DATABASE_URL.replace("+psycopg2", "+asyncpg"), poolclass=NullPool
    )
    sessions = async_sessionmaker(bind=async_engine, class_=AsyncSession, expire_on_commit=False)

    async def test_db():
        async with sessions() as session:
            try:
                yield session
                await session.commit()
            except Exception:
                await session.rollback()
                raise

    async def commit_without_queue(db, *args):
        await db.commit()

    # Jobs are created but not sent to Celery.
    monkeypatch.setattr(video, "commit_and_enqueue", commit_without_queue)
    monkeypatch.setattr(export_dataset, "commit_and_enqueue", commit_without_queue)
    app.dependency_overrides[get_db] = test_db
    app.dependency_overrides[get_s3] = lambda: None
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.clear()


def register(client, email, password="secret"):
    response = client.post("/api/v1/auth/register", json={"email": email, "password": password})
    assert response.status_code == 201, response.text
    return response.json()


def auth(body):
    return {"Authorization": f"Bearer {body['access_token']}"}


def make_admin(engine, email):
    with engine.begin() as conn:
        conn.execute(text("UPDATE dc_users SET role = 'admin' WHERE email = :email"), {"email": email})


def test_register_login_and_me(client):
    body = register(client, " Anna@Example.com ")
    assert body["user"]["email"] == "anna@example.com"
    assert body["user"]["role"] == "user"

    login = client.post(
        "/api/v1/auth/login", json={"email": "anna@example.com", "password": "secret"}
    )
    assert login.status_code == 200
    me = client.get("/api/v1/auth/me", headers=auth(login.json()))
    assert me.json()["email"] == "anna@example.com"


def test_registration_rejects_a_taken_email_and_a_short_password(client):
    register(client, "anna@example.com")
    taken = client.post(
        "/api/v1/auth/register", json={"email": "ANNA@example.com", "password": "secret"}
    )
    assert taken.status_code == 409
    short = client.post("/api/v1/auth/register", json={"email": "b@example.com", "password": "123"})
    assert short.status_code == 422
    too_long = client.post("/api/v1/auth/register", json={"email": "b@example.com", "password": "ż" * 40})
    assert too_long.status_code == 422


def test_wrong_password_is_rejected(client):
    register(client, "anna@example.com")
    response = client.post(
        "/api/v1/auth/login", json={"email": "anna@example.com", "password": "wrong"}
    )
    assert response.status_code == 401


def test_api_needs_a_valid_token(client):
    assert client.get("/api/v1/datasets/").status_code == 401
    bad = {"Authorization": "Bearer not-a-token"}
    assert client.get("/api/v1/datasets/", headers=bad).status_code == 401
    # Refresh tokens are not access tokens.
    body = register(client, "anna@example.com")
    refresh_as_access = {"Authorization": f"Bearer {body['refresh_token']}"}
    assert client.get("/api/v1/datasets/", headers=refresh_as_access).status_code == 401


def test_refresh_rotates_the_token_and_logout_revokes_it(client):
    body = register(client, "anna@example.com")

    first = client.post("/api/v1/auth/refresh", json={"refresh_token": body["refresh_token"]})
    assert first.status_code == 200
    # The used token no longer works.
    again = client.post("/api/v1/auth/refresh", json={"refresh_token": body["refresh_token"]})
    assert again.status_code == 401

    new_refresh = first.json()["refresh_token"]
    assert client.get("/api/v1/auth/me", headers=auth(first.json())).status_code == 200
    assert client.post("/api/v1/auth/logout", json={"refresh_token": new_refresh}).status_code == 204
    after_logout = client.post("/api/v1/auth/refresh", json={"refresh_token": new_refresh})
    assert after_logout.status_code == 401


def test_admin_only_endpoints(client, sync_db):
    user = auth(register(client, "user@example.com"))
    admin = auth(register(client, "admin@example.com"))
    make_admin(sync_db, "admin@example.com")

    assert client.post("/api/v1/gesture-classes/", json={"name": "B"}, headers=user).status_code == 403
    assert client.post("/api/v1/gesture-classes/", json={"name": "B"}, headers=admin).status_code == 200
    assert client.get("/api/v1/users/", headers=user).status_code == 403

    dataset = client.post("/api/v1/datasets/", json={"name": "D", "description": ""}, headers=user)
    dataset_id = dataset.json()["id"]
    assert client.delete(f"/api/v1/datasets/{dataset_id}", headers=user).status_code == 403
    assert client.delete(f"/api/v1/datasets/{dataset_id}", headers=admin).status_code == 204


def test_admin_changes_roles_but_not_their_own(client, sync_db):
    user_body = register(client, "user@example.com")
    admin_body = register(client, "admin@example.com")
    make_admin(sync_db, "admin@example.com")
    admin = auth(admin_body)

    promoted = client.patch(
        f"/api/v1/users/{user_body['user']['id']}/role", json={"role": "admin"}, headers=admin
    )
    assert promoted.json()["role"] == "admin"
    # The role is read from the database, so the existing token of the user is an admin's now.
    assert client.get("/api/v1/users/", headers=auth(user_body)).status_code == 200

    self_demotion = client.patch(
        f"/api/v1/users/{admin_body['user']['id']}/role", json={"role": "user"}, headers=admin
    )
    assert self_demotion.status_code == 409


def test_authors_of_datasets_clips_imports_and_exports(client, sync_db):
    anna_body = register(client, "anna@example.com")
    anna = auth(anna_body)
    bob = auth(register(client, "bob@example.com"))
    anna_ref = {"id": anna_body["user"]["id"], "email": "anna@example.com"}

    dataset = client.post("/api/v1/datasets/", json={"name": "D", "description": ""}, headers=anna)
    assert dataset.json()["created_by"] == anna_ref
    dataset_id = dataset.json()["id"]

    imported = client.post(
        "/api/v1/import-video-jobs/",
        json={"video_name": "v", "video_filepath": "videos/v.mp4", "video_description": "",
              "dataset_id": dataset_id},
        headers=anna,
    )
    assert imported.json()["created_by_id"] == anna_ref["id"]

    exported = client.post(
        "/api/v1/export-dataset-jobs/", json={"original_dataset_id": dataset_id}, headers=anna
    )
    assert exported.json()["created_by"] == anna_ref
    assert exported.json()["format"] == "raw"
    training = client.post(
        "/api/v1/export-dataset-jobs/",
        json={"original_dataset_id": dataset_id, "format": "training"},
        headers=anna,
    )
    assert training.json()["format"] == "training"
    jobs = client.get("/api/v1/export-dataset-jobs/", headers=bob).json()
    assert [job["created_by"] for job in jobs] == [anna_ref, anna_ref]

    # The worker creates the video with the author of the import.
    with sync_db.begin() as conn:
        video_id = conn.execute(text(
            "INSERT INTO videos (name, filepath, description, fps, total_length_seconds, created_by_id) "
            "VALUES ('v', 'videos/v.mp4', '', 30, 1, :author) RETURNING id"
        ), {"author": anna_ref["id"]}).scalar_one()
    videos = client.get("/api/v1/videos/", headers=bob).json()
    assert videos[0]["created_by"] == anna_ref

    clip_body = {"start_frame_index": 0, "end_frame_index": 5, "gesture_class_id": 1, "gesture_type_id": 1}
    clip = client.post(f"/api/v1/videos/{video_id}/clips", json=clip_body, headers=anna).json()
    assert clip["owner"] == anna_ref

    # Editing a clip makes the editor its owner.
    edited = client.patch(
        f"/api/v1/videos/clips/{clip['id']}", json={**clip_body, "end_frame_index": 6}, headers=bob
    ).json()
    assert edited["owner"]["email"] == "bob@example.com"
    clips = client.get(f"/api/v1/videos/{video_id}/clips", headers=anna).json()
    assert clips[0]["owner"]["email"] == "bob@example.com"


def test_records_outlive_their_author(client, sync_db):
    anna = auth(register(client, "anna@example.com"))
    client.post("/api/v1/datasets/", json={"name": "D", "description": ""}, headers=anna)
    with sync_db.begin() as conn:
        conn.execute(text("DELETE FROM dc_users WHERE email = 'anna@example.com'"))
    bob = auth(register(client, "bob@example.com"))

    datasets = client.get("/api/v1/datasets/", headers=bob).json()
    assert [(d["name"], d["created_by"]) for d in datasets] == [("D", None)]


def test_lists_show_the_measured_sizes(client, sync_db):
    anna = auth(register(client, "anna@example.com"))
    dataset_id = client.post("/api/v1/datasets/", json={"name": "D", "description": ""}, headers=anna).json()["id"]
    with sync_db.begin() as conn:
        measured = conn.execute(text(
            "INSERT INTO videos (name, filepath, dataset_id, size_bytes) VALUES ('m', 'm.mp4', :d, 1000) RETURNING id"
        ), {"d": dataset_id}).scalar_one()
        conn.execute(text("INSERT INTO landmarks (filepath, video_id, size_bytes) VALUES ('m.npy', :v, 200)"),
                     {"v": measured})
        # Imported before sizes were stored and not recomputed yet.
        old = conn.execute(text(
            "INSERT INTO videos (name, filepath, dataset_id) VALUES ('o', 'o.mp4', :d) RETURNING id"
        ), {"d": dataset_id}).scalar_one()
        conn.execute(text("INSERT INTO landmarks (filepath, video_id) VALUES ('o.npy', :v)"), {"v": old})

    videos = client.get(f"/api/v1/videos/?dataset_id={dataset_id}", headers=anna).json()
    assert [(v["size_bytes"], v["landmarks_size_bytes"]) for v in videos] == [(1000, 200), (None, None)]
    datasets = client.get("/api/v1/datasets/", headers=anna).json()
    assert [d["size_bytes"] for d in datasets] == [1200]
