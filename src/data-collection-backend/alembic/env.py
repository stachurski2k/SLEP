from logging.config import fileConfig

from sqlalchemy import engine_from_config
from sqlalchemy import pool

from alembic import context

from app.core.config import config as app_config

# load alembic config from alembic.ini
alembic_config = context.config

# override default url with the one from config
alembic_config.set_main_option("sqlalchemy.url", app_config.db_url_sync)


# Skipped when the API runs the migrations on startup (app/db/migrations.py), which has its own logging.
if alembic_config.config_file_name is not None and not alembic_config.attributes.get("skip_logging_config"):
    fileConfig(alembic_config.config_file_name)

# import data models
from app.db.database import Base
from app.models.video import Video
from app.models.import_video_job import ImportVideoJob, ImportVideoJobStatusEnum
from app.models.import_dataset_job import ImportDatasetJob
from app.models.export_dataset_job import ExportDatasetJob, ExportDatasetJobStatusEnum
from app.models.dataset import Dataset
from app.models.exported_dataset import ExportedDataset
from app.models.clip import Clip
from app.models.gesture_type import GestureType
from app.models.gesture_class import GestureClass
from app.models.landmarks import Landmark
from app.models.landmark_job import LandmarkJob
from app.models.user import User, RefreshToken


target_metadata = Base.metadata

def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode.

    This configures the context with just a URL
    and not an Engine, though an Engine is acceptable
    here as well.  By skipping the Engine creation
    we don't even need a DBAPI to be available.

    Calls to context.execute() here emit the given string to the
    script output.

    """
    url = alembic_config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Run migrations in 'online' mode.

    In this scenario we need to create an Engine
    and associate a connection with the context.

    """
    connectable = engine_from_config(
        alembic_config.get_section(alembic_config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    with connectable.connect() as connection:
        context.configure(
            connection=connection, target_metadata=target_metadata
        )

        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
