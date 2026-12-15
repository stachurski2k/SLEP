from logging.config import fileConfig

from alembic import context
from sqlalchemy import engine_from_config, pool

from shared.database import DATABASE_URL, Base

# Register every module's models in Base.metadata.
import modules.users.infrastructure.models  # noqa: F401,E402
import modules.auth.infrastructure.models  # noqa: F401,E402
import modules.learning.infrastructure.models  # noqa: F401,E402
import modules.progress.infrastructure.models  # noqa: F401,E402
import modules.statistics.infrastructure.models  # noqa: F401,E402

alembic_config = context.config

# The app connects with asyncpg; Alembic uses the synchronous psycopg2 driver on the same database.
alembic_config.set_main_option(
    "sqlalchemy.url", DATABASE_URL.replace("+asyncpg", "+psycopg2").replace("%", "%%")
)

# Skipped when the API runs the migrations on startup (shared/migrations.py), which has its own logging.
if alembic_config.config_file_name is not None and not alembic_config.attributes.get("skip_logging_config"):
    fileConfig(alembic_config.config_file_name)

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    context.configure(
        url=alembic_config.get_main_option("sqlalchemy.url"),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connectable = engine_from_config(
        alembic_config.get_section(alembic_config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    with connectable.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
