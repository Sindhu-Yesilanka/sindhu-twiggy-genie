"""Validate the actual Alembic connection before allowing schema changes."""
from alembic.util import CommandError

from backend.app.database import _url


def select_target(arguments, offline):
    if offline or arguments not in (["target=app"], ["target=test"]):
        raise CommandError("Supply exactly one online -x target=app or -x target=test")
    return arguments[0].split("=")[1]


def expected_identity(settings, target):
    pins = {"app": settings.app_migration_identity, "test": settings.test_migration_identity}
    pin = pins.get(target)
    fields = pin.get_secret_value().split("/") if pin else []
    if len(fields) != 3 or any(not part or part.strip() != part for part in fields):
        raise CommandError("Set the selected migration identity to project_id/tenant_id/database_name")
    primary = _url(settings.database_url)
    test = _url(settings.test_database_url) if settings.test_database_url else None
    selected = primary if target == "app" else test
    if not selected or "-pooler." in selected.host.lower():
        raise CommandError("Use a direct database endpoint for migrations")
    if test and primary.host.lower() == test.host.lower():
        raise CommandError("Application and test endpoints must differ")
    other = pins["test" if target == "app" else "app"]
    if other and other.get_secret_value():
        opposite = other.get_secret_value().split("/")
        if len(opposite) != 3 or fields[0] == opposite[0] or fields[1] == opposite[1]:
            raise CommandError("Check the separate application and test migration identities")
    return tuple(fields)


def verify_connection(connection, expected):
    # Finish the read-only transaction before Alembic starts its own transaction.
    with connection.begin():
        connection.exec_driver_sql("SET TRANSACTION READ ONLY")
        actual = connection.exec_driver_sql(
            "SELECT current_setting('neon.project_id', true), "
            "current_setting('neon.tenant_id', true), current_database()"
        ).one()
        if not all(actual) or tuple(actual) != expected:
            raise CommandError("Migration database identity mismatch or unavailable")
