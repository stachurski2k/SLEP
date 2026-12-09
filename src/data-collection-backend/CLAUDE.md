# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

FastAPI backend for video data collection and gesture recognition. Handles video ingestion, MediaPipe hand landmark extraction via Celery workers, and dataset export. Storage uses MinIO (S3-compatible).

## Commands

```bash
# Dependencies
uv sync

# Dev server (port 5000, auto-reload)
uvicorn app.main:app --host 0.0.0.0 --port 5000 --reload

# Database migrations
alembic revision --autogenerate -m "description"
alembic upgrade head
alembic current

# Celery worker
celery -A app.workers.celery_app worker --loglevel=info

# Celery Flower monitoring UI (http://localhost:5555)
celery -A app.workers.celery_app flower --port=5555

# Tests
pytest
pytest tests/path/to/test_file.py::test_name  # single test

# Docker (from this directory)
make docker-build
make docker-run PORT=5000

# Full stack (from parent SLEP/ directory)
docker-compose up -d
```

## Architecture

### Layer Structure

```
app/
  api/v1/         # FastAPI routers — thin, delegate to services
  services/       # Business logic (VideoService, S3Service)
  crud/           # Database operations (async SQLAlchemy)
  models/         # SQLAlchemy ORM models
  schemas/        # Pydantic request/response schemas
  workers/        # Celery app config + task definitions
  db/database.py  # Async engine + session factory
  core/config.py  # Pydantic settings (env vars)
  dependencies.py # FastAPI Depends() providers
```

### Async Database

Uses SQLAlchemy 2.0 async with `asyncpg` driver for the application. Alembic migrations use a **sync** `psycopg2` connection (`config.db_url_sync`). The API applies missing migrations on startup (`app/db/migrations.py`, called from the FastAPI lifespan in `app/main.py`); a failing migration stops the startup. Worker and Flower do not migrate. The session lifecycle is managed in `dependencies.py`: auto-commit on success, rollback on error.

### Celery Task Flow

Video import → `POST /api/v1/import-video-jobs/` (or `/upload` for multipart) → `VideoService.create_video_import_job()` → `commit_and_enqueue()` commits the job **before** publishing `process_video.delay(job_id)` (the worker reads the job in its own session) → worker downloads from S3, runs the MediaPipe hand and pose models in video mode (as the training and the model service), saves a `.npy`, uploads it to S3, then writes Video/Landmark/(Clip) and status `done` in one transaction. Exports follow the same pattern (`ExportDatasetService` → `export_dataset_task`). If publishing fails, the job is marked `error` and the API returns 503.

Worker config: `acks_late=True`, `prefetch_multiplier=1`, max 3 retries. Failures go through `retry_or_fail()`: transient errors put the job back to `in_queue` and retry; `PermanentTaskError`, `IntegrityError` and missing S3 objects (404) fail immediately with status `error`. Async DB code in tasks runs through `run_async()` on one event loop per worker process.

### Job Tracking Models

`ImportVideoJob` and `ExportDatasetJob` have `status` enums (`in_queue`, `processing`, `done`, `error`) for tracking async operations. `ExportedDataset` stores metadata about completed exports.

### S3/MinIO

`S3Service` wraps boto3. All video files and landmark CSVs are stored in MinIO. Supports presigned upload/download URLs. The MediaPipe hand and pose models are baked into the Docker image at `/app/models/hand_landmarker.task` and `/app/models/pose_landmarker_full.task`.

### Infrastructure (docker-compose in parent SLEP/)

- `postgres:17` on port 5432, DB: `slep`
- `redis:7-alpine` on port 6379 (Celery broker + backend)
- `minio` on port 9000 (S3 API), 9001 (web console)
- `data-collection-api` on port 5000
- `data-collection-worker` (Celery)
- `data-collection-flower` on port 5555

### Key Config (`app/core/config.py`)

Pydantic `BaseSettings` — reads from environment or `.env`. Exposes `db_url` (async asyncpg URL) and `db_url_sync` (sync psycopg2 URL for Alembic). Default values point to localhost for local dev.
