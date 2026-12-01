from __future__ import annotations

import os

from sqlalchemy import create_engine, pool

import yrfp.models  # noqa: F401  (registers all tables)
from alembic import context
from yrfp.core.db import Base

config = context.config
target_metadata = Base.metadata


def _url() -> str:
    url = os.environ.get("YRFP_DATABASE_URL")
    if not url:
        raise RuntimeError("Set YRFP_DATABASE_URL to run migrations")
    return url


def run_migrations_offline() -> None:
    context.configure(url=_url(), target_metadata=target_metadata, literal_binds=True, compare_type=True)
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connectable = config.attributes.get("connection")
    if connectable is not None:
        context.configure(connection=connectable, target_metadata=target_metadata, compare_type=True)
        with context.begin_transaction():
            context.run_migrations()
        return
    engine = create_engine(_url(), poolclass=pool.NullPool)
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata, compare_type=True)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
