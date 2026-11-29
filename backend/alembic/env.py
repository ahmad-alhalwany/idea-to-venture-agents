"""
Alembic async environment
=========================
Schema changes go here (tables, RLS, triggers).
initdb keeps only extensions + roles (01_extensions_and_roles.sql).
"""

import asyncio
from logging.config import fileConfig

from alembic import context
from sqlalchemy import pool
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import async_engine_from_config

from app.core.config import get_migrations_database_url, get_settings
from app.db.models import Base

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# Alembic يتصل كـ migrator فقط (DATABASE_URL_MIGRATIONS)
get_settings()  # يحمّل .env
config.set_main_option("sqlalchemy.url", get_migrations_database_url())

target_metadata = Base.metadata

# جداول يديرها LangGraph PostgresSaver — ليست جزءاً من models.py
_IGNORE_TABLES = {
    "checkpoints",
    "checkpoint_blobs",
    "checkpoint_writes",
    "checkpoint_migrations",
}


def include_object(object_, name, type_, reflected, compare_to):
    """يمنع autogenerate من حذف جداول الـ checkpointer."""
    if type_ == "table" and name in _IGNORE_TABLES:
        return False
    if type_ == "index" and getattr(object_, "table", None) is not None:
        if object_.table.name in _IGNORE_TABLES:
            return False
    return True


def run_migrations_offline() -> None:
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
        include_object=include_object,
    )
    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection: Connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        compare_type=True,
        include_object=include_object,
    )
    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations() -> None:
    connectable = async_engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    async with connectable.connect() as connection:
        await connection.run_sync(do_run_migrations)
    await connectable.dispose()


def run_migrations_online() -> None:
    asyncio.run(run_async_migrations())


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
