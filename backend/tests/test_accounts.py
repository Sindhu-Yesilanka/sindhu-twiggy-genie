"""Account API tests use only DatabaseCase's isolated Neon engine."""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
from unittest import TestCase
from unittest.mock import patch

import sqlalchemy as sa
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy.orm import Session

from backend.app.account_schemas import Signup
from backend.app.config import TokenSettings
from backend.app.database import DatabaseUnavailable, transaction
from backend.app.main import create_app
from backend.app.models import AuthToken, User, UserProfile
from backend.tests.test_database import DatabaseCase

SIGNUP = "/api/auth/signup"
LOGIN = "/api/auth/login"
LOGOUT = "/api/auth/logout"
PROFILE = "/api/profile"
EVAL = "/api/eval/token"
PREFS = {"city": " Bangalore ", "diet": "veg", "allergens": ["milk", "DAIRY"], "budget": 500}


def bearer(token):
    return {"Authorization": "Bearer " + token}


class ContractTests(TestCase):
    def test_defaults(self):
        self.assertEqual(TokenSettings.model_fields["regular_token_ttl_seconds"].default, 86400)
        self.assertEqual(TokenSettings.model_fields["eval_token_ttl_seconds"].default, 86400)

    def test_inputs(self):
        values = dict(PREFS, email=" Test@Example.com ", password="fixture only", address=" A ")
        parsed = Signup(**values)
        self.assertEqual(parsed.email, "test@example.com")
        self.assertEqual(parsed.allergens, ["dairy"])
        self.assertNotIn("password", parsed.model_dump())
        self.assertTrue(values["password"] not in repr(parsed))
        for field, bad in [("email", "bad"), ("password", "short"), ("password", " " * 12),
                           ("password", "é" * 513), ("address", " "), ("address", "x\x00y")]:
            with self.assertRaises(ValidationError):
                Signup(**{**values, field: bad})


class AccountTests(DatabaseCase):
    def setUp(self):
        super().setUp()
        self.app = create_app(engine=self.engine)
        self.client = self.enterContext(TestClient(self.app))
        self.login = {"email": f"{self.uid}@example.com", "password": "fixture only"}
        self.signup = dict(self.login, city="bombay", address=" Flat 2 ", diet="jain")

        def remember(session, context):
            if session.get_bind() is self.engine:
                self.ids.extend(row.id for row in session.new if isinstance(row, User))

        sa.event.listen(Session, "after_flush", remember)
        self.addCleanup(sa.event.remove, Session, "after_flush", remember)

    def issue(self, path=EVAL, body=PREFS):
        response = self.client.post(path, json=body)
        self.assertEqual(response.status_code, 201 if path == SIGNUP else 200)
        self.assertEqual(response.headers["cache-control"], "no-store")
        self.assertEqual(set(response.json()), {"token"})
        return response.json()["token"]

    def test_regular_sessions(self):
        first = bearer(self.issue(SIGNUP, self.signup))
        self.assertEqual(self.client.get(PROFILE, headers=first).json(), {
            "address": "Flat 2", "city": "Mumbai", "diet": "jain", "budget": 500, "allergens": []})
        other = bearer(self.issue(LOGIN, dict(self.login, email=self.login["email"].upper())))
        self.assertEqual(self.client.post(LOGOUT, headers=first).status_code, 204)
        self.assertEqual(self.client.post(LOGOUT, headers=first).status_code, 401)
        self.assertEqual(self.client.get(PROFILE, headers=first).status_code, 401)
        self.assertEqual(self.client.get(PROFILE, headers=other).status_code, 200)
        for body in (dict(self.login, password="wrong"), dict(self.login, email="absent@example.com")):
            response = self.client.post(LOGIN, json=body)
            self.assertEqual(response.status_code, 401)
            self.assertEqual(response.json(), {"detail": "Invalid credentials"})

    def test_concurrent_duplicate(self):
        barrier = Barrier(2)

        def signup(email):
            barrier.wait(timeout=10)
            return self.client.post(SIGNUP, json=dict(self.signup, email=email)).status_code

        email = self.login["email"]
        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(sorted(pool.map(signup, (email, email.upper()))), [201, 409])
        with transaction(self.engine) as session:
            uid = session.scalars(sa.select(User.id).filter_by(email=email)).one()
            self.assertIsNotNone(session.get(UserProfile, uid))
            self.assertIsNotNone(session.scalars(sa.select(AuthToken.id).filter_by(user_id=uid)).one())

    def test_fresh_eval_and_persistent_patch(self):
        a, b = self.issue(), self.issue()
        self.assertTrue(a != b)
        with transaction(self.engine) as session:
            owners = [self.app.state.auth.authenticate(session, token) for token in (a, b)]
            self.assertNotEqual(*owners)
            for uid in owners:
                user = session.get(User, uid)
                self.assertEqual(user.account_type, "eval")
                self.assertIsNone(user.email)
                self.assertIsNone(user.password_hash)
                self.assertIsNone(user.profile.address)
        changes = {"city": "Bombay", "address": "Unit 3", "diet": "eggetarian",
                   "allergens": ["groundnut", "peanuts"], "budget": 0}
        expected = dict(changes, city="Mumbai", allergens=["peanut"])
        self.assertEqual(self.client.patch(PROFILE, json=changes, headers=bearer(a)).json(), expected)
        self.engine.dispose()
        self.assertEqual(self.client.get(PROFILE, headers=bearer(a)).json(), expected)
        self.assertEqual(self.client.get(PROFILE, headers=bearer(b)).json(),
                         dict(PREFS, city="Bengaluru", address=None, allergens=["dairy"]))
        attack = {"user_id": str(owners[1]), "budget": 1}
        self.assertEqual(self.client.patch(PROFILE, headers=bearer(a), json=attack).status_code, 422)
        result = self.client.patch(PROFILE, headers=bearer(a), json={"diet": "nonveg"})
        self.assertEqual(result.json(), dict(expected, diet="nonveg"))

    def test_invalid_input_no_echo(self):
        for changes in ({"diet": "vegan"}, {"budget": True}, {"budget": -1}, {"budget": "500"},
                        {"budget": 2147483648}, {"city": "Atlantis"}, {"allergens": ["unknown"]},
                        {"allergens": "milk"}, {"user_id": str(self.uid)}, {"address": "extra"}):
            self.assertEqual(self.client.post(EVAL, json={**PREFS, **changes}).status_code, 422)
        for body in (dict(self.signup, email="bad"), dict(self.signup, extra=True)):
            response = self.client.post(SIGNUP, json=body)
            self.assertEqual(response.status_code, 422)
            self.assertTrue(self.login["password"] not in response.text)
        headers = bearer(self.issue())
        for invalid in ({}, {"budget": None}, {"address": " "}, {"allergens": ["?"]}):
            self.assertEqual(self.client.patch(PROFILE, json=invalid, headers=headers).status_code, 422)

    def test_invalid_sessions(self):
        raw = self.issue()
        with transaction(self.engine) as session:
            uid = self.app.state.auth.authenticate(session, raw)
            token = session.scalars(sa.select(AuthToken).filter_by(user_id=uid)).one()
            token.created_at -= timedelta(days=2)
            token.expires_at = token.created_at + timedelta(seconds=1)
        for headers in ({}, bearer("bad"), bearer("0"*64), bearer(raw), {"Authorization": "Basic x"},
                        [("Authorization", "Bearer x"), ("Authorization", "Bearer y")]):
            response = self.client.get(PROFILE, headers=headers)
            self.assertEqual(response.status_code, 401)
            self.assertEqual(response.headers["www-authenticate"], "Bearer")

    def test_rollback_and_unavailability(self):
        issue = self.app.state.auth.issue

        def fail(session, uid):
            issue(session, uid)
            raise sa.exc.SQLAlchemyError("private test detail")

        with patch.object(self.app.state.auth, "issue", fail):
            for path, body in ((SIGNUP, self.signup), (EVAL, PREFS)):
                response = self.client.post(path, json=body)
                self.assertEqual(response.status_code, 503)
                self.assertEqual(response.json(), {"detail": "Service unavailable"})
        self.assertEqual(len(self.ids), 4)
        with transaction(self.engine) as session:
            for model, key in ((User, User.id), (UserProfile, UserProfile.user_id),
                               (AuthToken, AuthToken.user_id)):
                self.assertIsNone(session.scalar(sa.select(model).where(key.in_(self.ids))))
        with patch.object(self.engine, "connect", side_effect=DatabaseUnavailable()):
            self.assertEqual(self.client.post(LOGIN, json=self.login).status_code, 503)
            self.assertEqual(self.client.get("/health").status_code, 200)
