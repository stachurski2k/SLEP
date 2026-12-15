from contextlib import asynccontextmanager

import pytest

from main import app


@asynccontextmanager
async def _no_database_startup(_app):
    yield


@pytest.fixture(autouse=True)
def skip_database_startup():
    """Tests replace services with fakes; TestClient must not migrate or seed a real database."""
    original = app.router.lifespan_context
    app.router.lifespan_context = _no_database_startup
    yield
    app.router.lifespan_context = original
