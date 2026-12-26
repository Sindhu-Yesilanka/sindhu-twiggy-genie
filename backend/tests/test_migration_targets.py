"""Offline Alembic entry-point tests. Never connect to a database."""
import runpy
import unittest
from unittest.mock import MagicMock, patch

from alembic.util import CommandError
from pydantic import SecretStr

from backend.app.config import DatabaseSettings
from backend.migrations.targets import expected_identity, select_target


class MigrationTargets(unittest.TestCase):
    def setUp(self):
        self.settings = DatabaseSettings(
            _env_file=None, database_url="postgresql://primary.invalid/shop",
            test_database_url="postgresql://isolated.invalid/shop",
            app_migration_identity="primary/tenant-a/shop",
            test_migration_identity="isolated/tenant-b/shop",
        )

    def test_exactly_one_online_selector(self):
        for args in ([], ["target"], ["target=other"], ["target=app", "target=test"],
                     ["target=app", "target=app"], ["target=test", "extra=1"]):
            with self.subTest(args=args), self.assertRaises(CommandError):
                select_target(args, False)
        with self.assertRaises(CommandError):
            select_target(["target=app"], True)

    def test_missing_or_invalid_pin(self):
        for value in (None, "", "a/b", "a//shop", "a/b/ ", "a/b/shop/extra"):
            self.settings.app_migration_identity = SecretStr(value) if value is not None else None
            with self.subTest(value=value), self.assertRaises(CommandError):
                expected_identity(self.settings, "app")
        self.settings.test_migration_identity = None
        with self.assertRaises(CommandError):
            expected_identity(self.settings, "test")

    def test_overlapping_pins(self):
        for value in ("primary/tenant-b/shop", "isolated/tenant-a/shop"):
            self.settings.test_migration_identity = SecretStr(value)
            for target in ("test", "app"):
                with self.assertRaises(CommandError):
                    expected_identity(self.settings, target)

    def test_same_host_and_pooled_endpoint(self):
        for host in ("PRIMARY.invalid", "test-pooler.invalid"):
            self.settings.test_database_url = SecretStr(f"postgresql://{host}/shop")
            with self.assertRaises(CommandError):
                expected_identity(self.settings, "test")
        self.settings.database_url = SecretStr("postgresql://primary-pooler.invalid/shop")
        with self.assertRaises(CommandError):
            expected_identity(self.settings, "app")

    def exercise(self, target, actual, allowed):
        context = MagicMock()
        context.get_x_argument.return_value = ["target=" + target]
        context.is_offline_mode.return_value = False
        with patch("alembic.context", context), patch(
            "backend.app.config.DatabaseSettings", return_value=self.settings
        ), patch("backend.app.database.application_engine") as app, patch(
            "backend.app.database.isolated_test_engine"
        ) as test:
            selected, unused = (app, test) if target == "app" else (test, app)
            engine = selected.return_value
            conn = engine.connect.return_value.__enter__.return_value
            conn.exec_driver_sql.return_value.one.return_value = actual
            if allowed:
                runpy.run_module("backend.migrations.env")
                context.run_migrations.assert_called_once_with()
                self.assertIs(context.configure.call_args.kwargs["connection"], conn)
            else:
                with self.assertRaises(CommandError) as caught:
                    runpy.run_module("backend.migrations.env")
                self.assertNotIn("tenant-", str(caught.exception))
                context.configure.assert_not_called()
                context.run_migrations.assert_not_called()
            selected.assert_called_once_with(self.settings)
            unused.assert_not_called()
            engine.dispose.assert_called_once()
            statements = [call.args[0] for call in conn.exec_driver_sql.call_args_list]
            self.assertEqual(statements[0], "SET TRANSACTION READ ONLY")
            self.assertIn("current_database()", statements[1])
            self.assertEqual(len(statements), 2)

    def test_verified_connections(self):
        self.exercise("app", ("primary", "tenant-a", "shop"), True)
        self.exercise("test", ("isolated", "tenant-b", "shop"), True)

    def test_wrong_or_missing_server_identity(self):
        for row in (("other", "tenant-a", "shop"), ("primary", "tenant-b", "shop"),
                    ("primary", "tenant-a", "other"), (None, None, "shop"),
                    ("isolated", "tenant-b", "shop")):
            with self.subTest(row=row):
                self.exercise("app", row, False)
        self.exercise("test", ("primary", "tenant-a", "shop"), False)
