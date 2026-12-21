"""One small runtime pool. Migrations and imports run in separate processes."""

import os
from contextlib import contextmanager

from sqlalchemy import create_engine, make_url
from sqlalchemy.exc import ArgumentError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool


def setting(name: str, default: int, maximum: int = 1_000_000) -> int:
    value = os.getenv(name, str(default))
    if (
        not value.isascii()
        or not value.isdecimal()
        or len(value) > 9
        or not 1 <= int(value) <= maximum
    ):
        raise RuntimeError(f"Invalid {name}")
    return int(value)


def connection_options():
    try:
        url = make_url(os.environ["DATABASE_URL"])
        if (
            url.drivername not in {"postgresql", "postgresql+psycopg"}
            or not url.host
            or not url.database
            or not url.username
            or url.port == 0
            or (url.port or 5432) > 65535
        ):
            raise ValueError
    except (KeyError, ValueError, ArgumentError):
        raise RuntimeError("Set DATABASE_URL to a PostgreSQL connection URI") from None

    # Ignore provider URL options. Always verify the certificate against the DNS
    # name in the URI, including when PGHOSTADDR points at a local forward.
    return dict(
        url=url.set(drivername="postgresql+psycopg").difference_update_query(url.query.keys()),
        connect_args={
            "sslmode": "verify-full",
            "sslrootcert": os.getenv("PGSSLROOTCERT", "system"),
            "connect_timeout": 4,
            "options": "-c statement_timeout=5000",
            "application_name": "twiggy",
        },
        hide_parameters=True,
    )


def runtime_pool():
    engine = create_async_engine(
        **connection_options(),
        pool_size=setting("DB_POOL_SIZE", 2, 10),
        max_overflow=0,
        pool_timeout=setting("DB_POOL_TIMEOUT_SECONDS", 5, 30),
        pool_pre_ping=True,
    )
    return engine, async_sessionmaker(engine, expire_on_commit=False)


@contextmanager
def maintenance_engine():
    engine = create_engine(**connection_options(), poolclass=NullPool)
    try:
        yield engine
    finally:
        engine.dispose()
