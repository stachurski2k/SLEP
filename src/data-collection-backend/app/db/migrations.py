import logging
from pathlib import Path

from alembic import command
from alembic.config import Config

logger = logging.getLogger(__name__)

ALEMBIC_INI = Path(__file__).resolve().parents[2] / "alembic.ini"


def upgrade_database() -> None:
    """Apply missing Alembic migrations (like EF Core's Database.Migrate()).

    Runs once when the API starts; a failing migration stops the startup, so the API never
    serves requests on an outdated schema.
    """
    alembic_config = Config(str(ALEMBIC_INI))
    # The app has its own logging; alembic.ini's config would replace it and silence app loggers.
    alembic_config.attributes["skip_logging_config"] = True
    logger.info("Applying database migrations...")
    command.upgrade(alembic_config, "head")
    logger.info("Database schema is up to date")
