"""
Alembic migration environment.
Uses synchronous psycopg2 URL for migrations (simpler setup).
Set DATABASE_SYNC_URL in .env for production.
"""

import os
from logging.config import fileConfig

from alembic import context
from sqlalchemy import engine_from_config, pool
from sqlmodel import SQLModel

# Import all models to populate metadata
import app.models  # noqa: F401

config = context.config
fileConfig(config.config_file_name)

target_metadata = SQLModel.metadata

# Allow DATABASE_URL env override (strips +asyncpg for sync migrations)
db_url = os.getenv("DATABASE_URL", config.get_main_option("sqlalchemy.url"))
if "+asyncpg" in db_url:
    db_url = db_url.replace("+asyncpg", "")
config.set_main_option("sqlalchemy.url", db_url)


def run_migrations_offline():
    context.configure(
        url=db_url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online():
    connectable = engine_from_config(
        config.get_section(config.config_ini_section),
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
