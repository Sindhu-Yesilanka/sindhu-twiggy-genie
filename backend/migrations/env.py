"""Explicit online migrations for application and isolated test databases."""

from alembic import context
from backend.migrations.targets import expected_identity, select_target, verify_connection

from backend.app.config import DatabaseSettings
from backend.app.database import (
    application_engine,
    isolated_test_engine,
)
from backend.app.models import Base


def run_migrations():
    target = select_target(context.get_x_argument(), context.is_offline_mode())
    settings = DatabaseSettings()
    expected = expected_identity(settings, target)

    if target == "test":
        engine = isolated_test_engine(settings)
    else:
        engine = application_engine(settings)

    try:
        with engine.connect() as connection:
            verify_connection(connection, expected)
            context.configure(
                connection=connection,
                target_metadata=Base.metadata,
                compare_server_default=True,
            )

            with context.begin_transaction():
                context.run_migrations()
    finally:
        engine.dispose()


run_migrations()
