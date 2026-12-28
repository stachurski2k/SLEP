import asyncio
import logging
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
import uvicorn

from shared.database import AsyncSessionLocal, engine
from shared.migrations import upgrade_database
from modules.auth.infrastructure.seed import ensure_default_admin
from modules.users.presentation.controllers import user_router
from modules.auth.presentation.controllers import auth_router
from modules.learning.presentation.controllers import learning_router
from modules.progress.presentation.controllers import progress_router
from modules.statistics.presentation.controllers import statistics_router
from modules.models.presentation import models_router

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("language-learning-backend")


@asynccontextmanager
async def lifespan(app: FastAPI):

    # Missing migrations are applied before the API accepts requests; an error stops the startup.
    await asyncio.to_thread(upgrade_database)
    async with AsyncSessionLocal() as session:
        await ensure_default_admin(session)

    yield

    logger.info("Closing connection pool...")
    await engine.dispose()
    logger.info("Connection pool closed.")


app = FastAPI(
    title="Language Learning Backend API",
    description="API SLEP",
    version="1.0.0",
    docs_url="/docs",
    redoc_url="/redoc",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:3000",
        "http://localhost:3001",
        "http://localhost:5173",
        "http://localhost:5174",
        "http://127.0.0.1:3000",
        "http://127.0.0.1:3001",
        "http://127.0.0.1:5173",
        "http://127.0.0.1:5174",
        "*",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(user_router, prefix="/api/v1")
app.include_router(user_router)
app.include_router(auth_router, prefix="/api/v1")
app.include_router(auth_router)
app.include_router(learning_router, prefix="/api/v1")
app.include_router(learning_router)
app.include_router(progress_router, prefix="/api/v1")
app.include_router(progress_router)
app.include_router(statistics_router, prefix="/api/v1")
app.include_router(statistics_router)
app.include_router(models_router, prefix="/api/v1")
app.include_router(models_router)


@app.get("/health", tags=["Health"])
async def health_check():
    return {
        "status": "ok",
        "service": "language-learning-backend",
        "version": "1.0.0",
    }


@app.get("/", tags=["Root"])
async def root():
    return {
        "message": "Language Learning API działa poprawnie",
        "docs": "/docs",
        "health": "/health",
        "users_api": "/api/v1/users",
        "auth_api": "/api/v1/auth",
        "learning_api": "/api/v1/units",
        "progress_api": "/api/v1/progress",
        "statistics_api": "/api/v1/statistics",
        "models_api": "/api/v1/models",
    }


if __name__ == "__main__":
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)
