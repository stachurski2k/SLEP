import asyncio
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError
from app.core.logging import setup_logging
from app.db.migrations import upgrade_database
from app.services.task_queue import TaskQueueError
from app.api.v1.videos import router as videos_router
from app.api.v1.s3 import router as s3_router
from app.api.v1.datasets import router as datasets_router
from app.api.v1.exported_datasets import router as exported_datasets_router
from app.api.v1.export_dataset_jobs import router as export_dataset_jobs_router
from app.api.v1.import_video_jobs import router as import_video_jobs_router
from app.api.v1.import_dataset_jobs import router as import_dataset_jobs_router
from app.api.v1.gesture_classes import router as gesture_classes_router
from app.api.v1.gesture_types import router as gesture_types_router
from app.api.v1.auth import router as auth_router
from app.api.v1.users import router as users_router
from app.dependencies import get_current_user

@asynccontextmanager
async def lifespan(app: FastAPI):
    # Missing migrations are applied before the API accepts requests; an error stops the startup.
    await asyncio.to_thread(upgrade_database)
    yield


app = FastAPI(
    lifespan=lifespan,
    title="Backend API",
    description="API for fullstack template",
    version="1.0.0",
    docs_url="/docs",
    redoc_url="/redoc",
)

setup_logging()

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:5174",
        "http://127.0.0.1:5174",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    # Paged lists report the number of all rows here (e.g. GET /videos/).
    expose_headers=["X-Total-Count"],
)

@app.exception_handler(TaskQueueError)
async def task_queue_error_handler(request: Request, exc: TaskQueueError):
    # The job is saved with status "error"; the queue (Redis) is unavailable.
    return JSONResponse(status_code=503, content={"detail": "Task queue is unavailable, try again later"})


@app.exception_handler(IntegrityError)
async def integrity_error_handler(request: Request, exc: IntegrityError):
    # A database constraint was violated (e.g. a record is still referenced); the session was rolled back.
    return JSONResponse(
        status_code=409,
        content={"detail": "The operation conflicts with related records in the database"},
    )


app.include_router(auth_router, prefix="/api/v1")

# Everything else needs a logged-in user (a new router added here is protected too); endpoints
# limited to administrators add require_admin themselves.
logged_in = [Depends(get_current_user)]
for router in (
    videos_router,
    s3_router,
    datasets_router,
    exported_datasets_router,
    export_dataset_jobs_router,
    import_video_jobs_router,
    import_dataset_jobs_router,
    gesture_classes_router,
    gesture_types_router,
    users_router,
):
    app.include_router(router, prefix="/api/v1", dependencies=logged_in)

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=5000, reload=True)
