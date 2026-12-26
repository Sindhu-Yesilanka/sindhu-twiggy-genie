"""Synchronous PostgreSQL connections and transaction-scoped sessions."""
from contextlib import contextmanager
from collections.abc import Iterator

import certifi
import sqlalchemy as sa
from pydantic import SecretStr
from sqlalchemy.engine import Engine, URL, make_url
from sqlalchemy.orm import Session

from .config import DatabaseSettings


class DatabaseUnavailable(RuntimeError):
    """Connection failure with driver details removed."""


def _url(secret: SecretStr) -> URL:
    try:
        url = make_url(secret.get_secret_value())
    except (ValueError, sa.exc.ArgumentError):
        raise ValueError("Invalid database URL") from None
    if url.drivername not in {"postgres", "postgresql", "postgresql+psycopg"} or not url.host or not url.database:
        raise ValueError("Expected a PostgreSQL host and database")
    if set(url.query) - {"sslmode", "channel_binding"}:
        raise ValueError("Unsupported database connection options")
    return url.set(drivername="postgresql+psycopg")


def _engine(url: URL) -> Engine:
    options = {"connect_timeout": 12}
    if url.host not in {"localhost", "127.0.0.1", "::1"}:
        options.update(sslmode="verify-full", sslrootcert=certifi.where())
    engine = sa.create_engine(
        url, connect_args=options, pool_pre_ping=True, pool_size=3, max_overflow=2,
        pool_timeout=10, hide_parameters=True,
    )

    @sa.event.listens_for(engine, "do_connect")
    def connect(dialect, connection_record, args, kwargs):
        try:
            return dialect.connect(*args, **kwargs)
        except sa.exc.SQLAlchemyError:
            raise DatabaseUnavailable("Database connection failed") from None
        except dialect.dbapi.Error:
            raise DatabaseUnavailable("Database connection failed") from None

    return engine


def application_engine(settings: DatabaseSettings) -> Engine:
    return _engine(_url(settings.database_url))


@contextmanager
def transaction(engine: Engine) -> Iterator[Session]:
    """Commit on success. Roll back on exception and always release the session."""
    with Session(engine) as session, session.begin():
        yield session


def _identity(connection) -> tuple[str, str]:
    """Read server identity inside a read-only transaction, without logging identifiers."""
    with connection.transaction():
        connection.execute("SET TRANSACTION READ ONLY")
        row = connection.execute(
            "SELECT current_setting('neon.project_id', true), current_setting('neon.tenant_id', true)"
        ).fetchone()
        if not all(row):
            raise RuntimeError("Cannot verify Neon project isolation")
        return row


def isolated_test_engine(settings: DatabaseSettings) -> Engine:
    """Fail closed before handing any writable test connection to Alembic or tests."""
    if not settings.test_database_url:
        raise ValueError("TEST_DATABASE_URL is required")
    target = _url(settings.test_database_url)
    primary = _url(settings.database_url)
    if target.host == primary.host or "-pooler." in target.host:
        raise ValueError("Use a separate, direct Neon test endpoint")
    app = application_engine(settings)
    try:
        with app.connect() as connection:
            identity = _identity(connection.connection.driver_connection)
    finally:
        app.dispose()

    engine = _engine(target)

    @sa.event.listens_for(engine, "connect")
    def require_isolated_project(connection, record):
        project, tenant = _identity(connection)
        if project == identity[0] or tenant == identity[1]:
            raise RuntimeError("Test target overlaps the application project")

    return engine
