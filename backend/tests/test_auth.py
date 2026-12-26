"""Module 3B. No credentials or database URLs in assertion messages."""
import hashlib
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch
from uuid import uuid4

import sqlalchemy as sa
from pydantic import ValidationError

from backend.app.auth import AuthService, hash_password, verify_password
from backend.app.config import TokenSettings
from backend.app.database import transaction
from backend.app.models import AuthToken, User
from backend.tests import test_database


class CredentialTests(unittest.TestCase):
    def test_argon2id_and_independent_salts(self):
        password = "  café 🔐  "
        first, second = hash_password(password), hash_password(password)
        self.assertTrue(first.startswith("$argon2id$"))
        self.assertTrue(first.split("$")[4] != second.split("$")[4])
        for encoded in (first, second):
            self.assertTrue(verify_password(password, encoded))
            self.assertFalse(verify_password(password.strip(), encoded))

    def test_invalid_password_and_hash(self):
        for value in (None, b"bytes", "", "\ud800", "x" * 1025, "é" * 513):
            with self.assertRaisesRegex(ValueError, "Invalid password input"):
                hash_password(value)
            self.assertFalse(verify_password(value, "invalid"))
        encoded = hash_password("x")
        for value in (None, b"bytes", "", encoded[:-1], encoded.replace("65536", "999999999"),
                      encoded.replace("argon2id", "argon2i"), encoded[:-1] + "B"):
            self.assertFalse(verify_password("x", value))

    def test_invalid_lifetimes(self):
        for field in ("regular_token_ttl_seconds", "eval_token_ttl_seconds"):
            for value in (0, -1, 31536001, "invalid"):
                with self.assertRaises(ValidationError):
                    TokenSettings(_env_file=None, **{field: value})

    def test_malformed_tokens_rejected_before_query(self):
        service = AuthService()
        for value in (None, b"bytes", "", "f"*63, "f"*65, "G"*64, "é"*64, "0"*64+"\n"):
            self.assertIsNone(service.authenticate(None, value))
            self.assertFalse(service.revoke(None, uuid4(), value))


class TokenTests(test_database.DatabaseCase):
    def setUp(self):
        super().setUp()
        self.service = AuthService(TokenSettings(_env_file=None, regular_token_ttl_seconds=120,
                                                  eval_token_ttl_seconds=30))

    def test_persistence_digest_and_lifetimes(self):
        encoded = hash_password("sample")
        with transaction(self.engine) as session:
            session.add(User(id=self.uid, account_type="regular", password_hash=encoded,
                             email=f"{self.uid}@example.invalid"))
            session.add(User(id=self.ids[1], account_type="eval"))
            secrets = [self.service.issue(session, uid) for uid in self.ids]
        self.engine.dispose()
        with transaction(self.engine) as session:
            self.assertTrue(verify_password("sample", session.get(User, self.uid).password_hash))
            for uid, secret, ttl in zip(self.ids, secrets, [120, 30]):
                raw = secret.get_secret_value()
                self.assertTrue(raw not in repr(secret) and raw not in str(secret))
                self.assertTrue(len(raw) == 64)
                row = session.scalars(sa.select(AuthToken).filter_by(user_id=uid)).one()
                self.assertTrue(row.token_hash == hashlib.sha256(raw.encode()).digest())
                self.assertEqual(row.expires_at - row.created_at, timedelta(seconds=ttl))
                self.assertEqual(self.service.authenticate(session, raw), uid)

    def test_independent_sessions_and_owner_scoped_revocation(self):
        with transaction(self.engine) as session:
            session.add_all(User(id=uid, account_type="eval") for uid in self.ids)
            a, b, c = [self.service.issue(session, uid).get_secret_value()
                       for uid in (self.uid, self.uid, self.ids[1])]
            self.assertEqual(len({a, b, c}), 3)
            self.assertIsNone(self.service.authenticate(session, "0"*64))
            self.assertFalse(self.service.revoke(session, self.ids[1], a))
            self.assertEqual(self.service.authenticate(session, a), self.uid)
            self.assertTrue(self.service.revoke(session, self.uid, a))
            self.assertFalse(self.service.revoke(session, self.uid, a))
        with transaction(self.engine) as session:
            self.assertIsNone(self.service.authenticate(session, a))
            self.assertEqual(self.service.authenticate(session, b), self.uid)
            self.assertEqual(self.service.authenticate(session, c), self.ids[1])

    def test_exact_expiry(self):
        start = datetime(2030, 1, 1, tzinfo=timezone.utc)
        with transaction(self.engine) as session, patch("backend.app.auth._clock") as clock:
            clock.return_value = sa.literal(start)
            session.add(User(id=self.uid, account_type="eval"))
            raw = self.service.issue(session, self.uid).get_secret_value()
            for offset, valid in [(-1, False), (0, True), (29999999, True),
                                  (30000000, False), (30000001, False)]:
                clock.return_value = sa.literal(start + timedelta(microseconds=offset))
                self.assertEqual(self.service.authenticate(session, raw), self.uid if valid else None)
            self.assertFalse(self.service.revoke(session, self.uid, raw))

    def test_issue_rolls_back_with_user(self):
        with self.assertRaisesRegex(RuntimeError, "abort"):
            with transaction(self.engine) as session:
                session.add(User(id=self.uid, account_type="eval"))
                raw = self.service.issue(session, self.uid).get_secret_value()
                self.assertEqual(self.service.authenticate(session, raw), self.uid)
                raise RuntimeError("abort")
        with transaction(self.engine) as session:
            self.assertIsNone(session.get(User, self.uid))
            self.assertIsNone(self.service.authenticate(session, raw))
