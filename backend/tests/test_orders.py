"""Checkout regression tests use only DatabaseCase's isolated Neon project."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from threading import Barrier
from unittest.mock import patch
from uuid import UUID

import sqlalchemy as sa
from fastapi.testclient import TestClient

from backend.app.checkout import digest
from backend.app.commerce import CartService
from backend.app.database import transaction
from backend.app.main import create_app
from backend.app.models import Confirmation, Order, OrderItem, User, UserProfile
from backend.app.orders import database_time
from backend.tests.test_database import DatabaseCase

ORDERS = "/api/orders"
PREVIEW = ORDERS + "/preview"
PLACE = ORDERS + "/place"
CART = "/api/cart"


class OrderTests(DatabaseCase):
    def setUp(self):
        super().setUp()
        self.app = create_app(engine=self.engine)
        self.client = self.enterContext(TestClient(self.app))
        self.now = datetime(2030, 1, 1, tzinfo=timezone.utc)
        self.app.state.order_clock = lambda session: self.now
        self.headers = self.account(self.uid)

    def account(self, uid):
        with transaction(self.engine) as session:
            session.add(User(id=uid, account_type="eval",
                             profile=UserProfile(city="Bengaluru", diet="nonveg")))
            secret = self.app.state.auth.issue(session, uid)
        return {"Authorization": "Bearer " + secret.get_secret_value()}

    def call(self, method, path, body=None, status=200, headers=None):
        response = self.client.request(method, path, json=body,
                                       headers=self.headers if headers is None else headers)
        self.assertEqual(response.status_code, status)
        return response.json()

    def add(self, dish="D0001", qty=1, **extra):
        return self.call("POST", CART + "/items", dict(dish_id=dish, quantity=qty, **extra))

    def preview(self):
        return self.call("POST", PREVIEW)["confirmation_id"]

    def place(self, key, status=200, extra=False, headers=None):
        body = {"confirmation_id": key, "approve_high_value": extra}
        return self.call("POST", PLACE, body, status, headers)

    def test_normal_checkout_and_persistent_snapshot(self):
        self.app.state.order_clock = database_time
        cart = self.add(qty=2)
        preview = self.call("POST", PREVIEW)
        self.assertIsNone(preview["profile"]["address"])
        self.assertEqual(preview["cart"], cart)
        key = preview["confirmation_id"]
        with transaction(self.engine) as session:
            record = session.get(Confirmation, digest(key))
            self.assertEqual(record.expires_at - record.issued_at, timedelta(seconds=300))
        order = self.place(key)
        self.assertEqual(order["status"], "PLACED")
        self.assertTrue(order["simulated"])
        self.assertEqual(order["total"], 686)
        self.assertEqual(order["items"][0]["dish_id"], "D0001")
        self.assertEqual(order["items"][0]["unit_price"], 343)
        self.assertEqual(order["items"][0]["quantity"], 2)
        after = self.call("GET", CART)
        self.assertEqual(after["items"], [])
        self.assertEqual(after["version"], cart["version"] + 1)
        self.engine.dispose()
        with patch.object(self.app.state.catalog, "dish", side_effect=AssertionError("live read")):
            self.assertEqual(self.call("GET", ORDERS)[0]["items"], order["items"])
        with transaction(self.engine) as session:
            saved = session.get(Order, UUID(order["order_id"]))
            self.assertIsNone(saved.profile_snapshot["address"])
            self.assertIsNotNone(session.get(Confirmation, digest(key)).consumed_at)
        for model, values in [(Order, {"total": 1}), (OrderItem, {"unit_price": 1})]:
            column = Order.id if model == Order else OrderItem.order_id
            with self.assertRaises(sa.exc.DBAPIError):
                with transaction(self.engine) as session:
                    session.execute(sa.update(model).where(column == UUID(order["order_id"])).values(**values))

    def test_missing_invalid_and_expiry(self):
        self.call("POST", PREVIEW, status=409)
        cart = self.add()
        self.call("POST", PREVIEW, headers={}, status=401)
        self.call("POST", PLACE, {}, 422)
        self.place("bad", 422)
        self.place("0"*64, 409)
        first = self.preview()
        self.now += timedelta(seconds=300)
        self.assertEqual(self.place(first, 409)["detail"], "expired_confirmation")
        self.assertEqual(self.call("GET", CART), cart)
        self.assertEqual(self.call("GET", ORDERS), [])

    def test_cart_and_address_invalidations(self):
        self.add()
        first = self.preview()
        self.add()
        self.assertEqual(self.place(first, 409)["detail"], "stale_confirmation")
        second = self.preview()
        self.call("PATCH", "/api/profile", {"address": "Unit 4"})
        self.assertEqual(self.place(second, 409)["detail"], "stale_confirmation")
        self.assertEqual(self.call("GET", ORDERS), [])

    def test_recheck_allergens_and_diet(self):
        self.add("D0010")
        self.add("D0002")
        key = self.preview()
        self.call("PATCH", "/api/profile", {"diet": "veg", "allergens": ["peanut"]})
        self.assertEqual(self.place(key, 409)["detail"], "cart_blocked")
        self.call("POST", PREVIEW, status=409)
        self.assertTrue(self.call("GET", CART)["blocked"])

    def test_recheck_price_budget_and_open_status(self):
        self.add(max_total=350)
        key = self.preview()
        catalog = self.app.state.catalog
        for price, reason in [(344, "stale_confirmation"), (351, "cart_blocked")]:
            with patch.dict(catalog._dishes["D0001"], price=price):
                self.assertEqual(self.place(key, 409)["detail"], reason)
        with patch.dict(catalog._restaurants["R001"], is_open=False):
            self.assertEqual(self.place(key, 409)["detail"], "cart_blocked")
        self.assertEqual(self.call("GET", ORDERS), [])
        self.assertEqual(self.call("GET", CART)["total"], 343)

    def test_exact_threshold(self):
        self.add("D1354", 20)
        key = self.preview()
        self.now += timedelta(seconds=300, microseconds=-1)
        order = self.place(key)
        self.assertEqual(order["total"], 2000)
        self.place(key, 409)

    def test_two_stage_and_replay(self):
        self.add(qty=5)
        original = self.add("D0005")
        key = self.preview()
        self.place(key, 409, extra=True)
        challenge = self.place(key)
        self.assertEqual(challenge["stage"], "EXTRA_APPROVAL_REQUIRED")
        second = challenge["confirmation_id"]
        self.assertTrue(key != second)
        self.assertEqual(self.call("GET", ORDERS), [])
        self.assertEqual(self.call("GET", CART), original)
        self.place(key, 409)
        self.place(second, 409)
        order = self.place(second, extra=True)
        self.assertEqual(order["total"], 2001)
        self.place(second, 409, extra=True)
        self.assertEqual(len(self.call("GET", ORDERS)), 1)

    def test_extra_challenge_expires_and_revalidates(self):
        self.add(qty=6)
        first = self.preview()
        self.now += timedelta(seconds=290)
        second = self.place(first)["confirmation_id"]
        self.now += timedelta(seconds=10)
        self.assertEqual(self.place(second, 409, True)["detail"], "expired_confirmation")
        third = self.place(self.preview())["confirmation_id"]
        self.add()
        self.assertEqual(self.place(third, 409, True)["detail"], "stale_confirmation")

    def test_cross_user(self):
        other = self.account(self.ids[1])
        self.add()
        key = self.preview()
        self.place(key, 409, headers=other)
        order = self.place(key)
        path = ORDERS + "/" + order["order_id"]
        self.call("GET", path, headers=other, status=404)
        self.call("POST", path + "/cancel", headers=other, status=404)
        self.assertEqual(self.call("GET", ORDERS, headers=other), [])
        self.assertEqual(self.call("GET", path)["status"], "PLACED")

    def test_concurrent_placement_and_sibling_preview(self):
        self.add()
        key, sibling = self.preview(), self.preview()
        barrier = Barrier(2)

        def submit(_):
            barrier.wait(timeout=10)
            return self.client.post(PLACE, json={"confirmation_id": key}, headers=self.headers).status_code

        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(sorted(pool.map(submit, range(2))), [200, 409])
        self.add()
        self.place(sibling, 409)
        self.assertEqual(len(self.call("GET", ORDERS)), 1)

    def test_rollback_after_clear(self):
        cart = self.add(qty=6)
        final = self.place(self.preview())["confirmation_id"]
        original = CartService.clear_after_placement

        def fail(service):
            original(service)
            raise sa.exc.SQLAlchemyError("after clear")

        with patch.object(CartService, "clear_after_placement", fail):
            self.place(final, 503, True)
        self.assertEqual(self.call("GET", CART), cart)
        self.assertEqual(self.call("GET", ORDERS), [])
        self.assertEqual(self.place(final, extra=True)["status"], "PLACED")

    def test_lifecycle_and_late_cancellation(self):
        self.add()
        order = self.place(self.preview())
        path = ORDERS + "/" + order["order_id"]
        start = self.now
        duration = timedelta(minutes=order["eta_minutes"])
        for fraction, state in [(0, "PLACED"), (.1, "ACCEPTED"), (.25, "PREPARING"),
                                (.75, "OUT_FOR_DELIVERY"), (1, "DELIVERED")]:
            self.now = start + duration * fraction
            self.assertEqual(self.call("GET", path)["status"], state)
            if fraction >= .25:
                self.call("POST", path + "/cancel", status=409)
        self.engine.dispose()
        self.assertEqual(self.call("GET", ORDERS)[0]["status"], "DELIVERED")

    def test_cancel_terminal(self):
        for fraction in (0, .1):
            self.add()
            order = self.place(self.preview())
            path = ORDERS + "/" + order["order_id"]
            self.now += timedelta(minutes=order["eta_minutes"]) * fraction
            self.assertEqual(self.call("POST", path + "/cancel")["status"], "CANCELLED")
            self.now += timedelta(days=1)
            self.call("POST", path + "/cancel", status=409)
            self.assertEqual(self.call("GET", path)["status"], "CANCELLED")
        self.assertEqual(len(self.call("GET", ORDERS)), 2)
