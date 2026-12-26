"""PostgreSQL integration tests. Only run against a verified separate Neon project."""
from datetime import datetime, timedelta, timezone
from importlib import import_module
from secrets import token_bytes
import unittest
from uuid import uuid4

import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations
from pydantic import SecretStr, ValidationError

from backend.app.config import DatabaseSettings
from backend.app.database import isolated_test_engine, transaction
from backend.app.models import AuthToken, User, UserProfile


class ConfigurationTests(unittest.TestCase):
    def test_missing_and_same_target_refused(self):
        settings = DatabaseSettings(_env_file=None, database_url=SecretStr("postgresql://localhost/dev"),
                                    test_database_url=None)
        with self.assertRaisesRegex(ValueError, "TEST_DATABASE_URL"):
            isolated_test_engine(settings)
        settings.test_database_url = settings.database_url
        with self.assertRaisesRegex(ValueError, "separate"):
            isolated_test_engine(settings)
        self.assertNotIn("localhost", repr(settings))


class DatabaseCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            settings = DatabaseSettings()
        except ValidationError as exc:
            if all(e["type"] == "missing" for e in exc.errors()):
                raise unittest.SkipTest("PostgreSQL integration requires configured database URLs") from None
            raise
        if not settings.test_database_url:
            raise unittest.SkipTest("Missing TEST_DATABASE_URL")
        cls.engine = isolated_test_engine(settings)
        cls.addClassCleanup(cls.engine.dispose)
        with cls.engine.connect() as conn:
            if conn.scalar(sa.text("SELECT version_num FROM public.alembic_version")) != "0004":
                raise RuntimeError("Apply the conversation migration before running database tests")

    def setUp(self):
        self.ids = [uuid4(), uuid4()]
        self.uid = self.ids[0]
        self.expiry = datetime.now(timezone.utc) + timedelta(hours=1)
        self.addCleanup(self.remove_owned_rows)

    def remove_owned_rows(self):
        with transaction(self.engine) as session:
            session.execute(sa.delete(User).where(User.id.in_(self.ids)))


class PersistenceTests(DatabaseCase):
    def regular(self, index=0):
        return User(id=self.ids[index], account_type="regular",
                    email=f"{self.uid}@example.invalid", password_hash="fixture-hash")

    def reject(self, row, code, constraint=None):
        with self.assertRaises(sa.exc.IntegrityError) as error:
            with transaction(self.engine) as session:
                session.add(row)
                session.flush()
        self.assertEqual(error.exception.orig.sqlstate, code)
        if constraint:
            self.assertEqual(error.exception.orig.diag.constraint_name, constraint)

    def test_persistence_relationships_and_cascade(self):
        with transaction(self.engine) as session:
            user = self.regular()
            user.profile = UserProfile(city="Pune", diet="jain", allergens=["peanut"])
            user.tokens = [AuthToken(token_hash=token_bytes(32), expires_at=self.expiry)]
            session.add(user)
        self.engine.dispose()  # force a new physical connection
        with transaction(self.engine) as session:
            user = session.get(User, self.uid)
            self.assertEqual(user.profile.budget, 500)
            self.assertEqual(user.profile.allergens, ["peanut"])
            self.assertEqual(len(user.tokens), 1)
            self.assertIsNotNone(user.tokens[0].created_at.tzinfo)
            user.profile.budget = 700
            user.profile.allergens.append("soy")
        with transaction(self.engine) as session:
            profile = session.get(UserProfile, self.uid)
            self.assertEqual(profile.budget, 700)
            self.assertEqual(profile.allergens, ["peanut", "soy"])
            session.execute(sa.delete(User).where(User.id == self.uid))
        with transaction(self.engine) as session:
            self.assertIsNone(session.get(UserProfile, self.uid))
            self.assertIsNone(session.scalar(sa.select(AuthToken).filter_by(user_id=self.uid)))

    def test_downgrade_refuses_populated_tables(self):
        revision = import_module("backend.migrations.versions.0001_initial_identity_tables")
        # Always roll back this connection, including any unexpected transactional DDL.
        with self.engine.connect() as connection:
            connection.execute(sa.insert(User).values(id=self.uid, account_type="eval"))
            with Operations.context(MigrationContext.configure(connection)):
                with self.assertRaisesRegex(RuntimeError, "Refusing to drop populated"):
                    revision.downgrade()

    def test_unique_email_profile_and_digest(self):
        digest = token_bytes(32)
        with transaction(self.engine) as session:
            user = self.regular()
            user.profile = UserProfile(city="Mumbai", diet="veg")
            user.tokens = [AuthToken(token_hash=digest, expires_at=self.expiry)]
            session.add(user)
        self.reject(self.regular(1), "23505")
        self.reject(UserProfile(user_id=self.uid, city="Delhi", diet="nonveg"), "23505")
        self.reject(AuthToken(user_id=self.uid, token_hash=digest, expires_at=self.expiry), "23505")

    def test_foreign_keys(self):
        self.reject(UserProfile(user_id=self.uid, city="Pune", diet="veg"), "23503")
        self.reject(AuthToken(user_id=self.uid, token_hash=token_bytes(32), expires_at=self.expiry), "23503")

    def test_account_types(self):
        for fields in ({"account_type": "regular"}, {"account_type": "eval", "password_hash": "invalid"},
                       {"account_type": "other"}, {"account_type": "regular",
                        "email": "Upper@example.invalid", "password_hash": "fixture-hash"}):
            self.reject(User(id=self.uid, **fields), "23514", "ck_users_credentials")
        with transaction(self.engine) as session:
            session.add_all(User(id=uid, account_type="eval") for uid in self.ids)

    def test_profile_checks(self):
        with transaction(self.engine) as session:
            session.add(User(id=self.uid, account_type="eval"))
        for field, value in (("diet", "invalid"), ("city", " "), ("address", ""),
                             ("allergens", ["unknown"]), ("allergens", [None]), ("budget", -1)):
            with self.subTest(field=field):
                fields = {"city": "Bengaluru", "diet": "eggetarian", field: value}
                self.reject(UserProfile(user_id=self.uid, **fields), "23514", f"ck_profiles_{field}")

    def test_token_checks(self):
        with transaction(self.engine) as session:
            session.add(User(id=self.uid, account_type="eval"))
        past = self.expiry - timedelta(days=1)
        for kind, values in (("digest", {"token_hash": token_bytes(31)}),
                             ("expiry", {"expires_at": past}), ("revocation", {"revoked_at": past})):
            fields = {"token_hash": token_bytes(32), "expires_at": self.expiry, **values}
            self.reject(AuthToken(user_id=self.uid, **fields), "23514", "ck_tokens_" + kind)

    def test_failed_profile_rolls_back_flushed_user(self):
        with self.assertRaises(sa.exc.IntegrityError) as error:
            with transaction(self.engine) as session:
                session.add(User(id=self.uid, account_type="eval"))
                session.flush()
                session.add(UserProfile(user_id=self.uid, city="Delhi", diet="veg", budget=-1))
        self.assertEqual(error.exception.orig.sqlstate, "23514")
        with transaction(self.engine) as session:
            self.assertIsNone(session.get(User, self.uid))
