"""Cart regression cases use real dataset IDs and the isolated PostgreSQL engine."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import patch

import sqlalchemy as sa
from fastapi.testclient import TestClient

from backend.app.catalog import Profile
from backend.app.commerce import CartService
from backend.app.database import transaction
from backend.app.main import create_app
from backend.app.models import User, UserProfile
from backend.tests.test_database import DatabaseCase

CART = "/api/cart"
ITEMS = CART + "/items"


class CartTests(DatabaseCase):
    def setUp(self):
        super().setUp()
        self.app = create_app(engine=self.engine)
        self.client = self.enterContext(TestClient(self.app))
        self.headers = self.account(self.uid)

    def account(self, uid):
        with transaction(self.engine) as session:
            session.add(User(id=uid, account_type="eval", profile=UserProfile(city="Bengaluru", diet="nonveg")))
            secret = self.app.state.auth.issue(session, uid)
        return {"Authorization": "Bearer " + secret.get_secret_value()}

    def result(self, response, status=200):
        self.assertEqual(response.status_code, status)
        return response.json()

    def view(self):
        return self.result(self.client.get(CART, headers=self.headers))

    def add(self, dish="D0001", status=200, **fields):
        return self.result(self.client.post(ITEMS, headers=self.headers, json={"dish_id": dish, **fields}), status)

    def change(self, dish, quantity, status=200, **fields):
        return self.result(self.client.patch(f"{ITEMS}/{dish}", headers=self.headers,
                                             json={"quantity": quantity, **fields}), status)

    def remove(self, dish):
        return self.result(self.client.delete(f"{ITEMS}/{dish}", headers=self.headers))

    def profile(self, **fields):
        self.result(self.client.patch("/api/profile", headers=self.headers, json=fields))

    def test_multi_turn_persistence_and_removal(self):
        self.assertEqual(self.view()["version"], 0)
        first = self.add()
        eta = self.app.state.catalog.eta_minutes(Profile("Bengaluru", "nonveg"), "D0001")
        self.assertEqual((first["restaurant_id"], first["total"], first["eta_minutes"]), ("R001", 343, eta))
        self.assertEqual(self.add()["items"][0]["quantity"], 2)
        self.assertEqual(self.change("D0001", 3)["total"], 1029)
        both = self.add("D0005", quantity=2)
        self.assertEqual(both["total"], 1601)
        self.assertEqual(both["eta_minutes"], max(line["eta_minutes"] for line in both["items"]))
        self.assertEqual(both["version"], 4)
        self.engine.dispose()
        self.assertEqual(self.view(), both)
        self.assertEqual(self.remove("D0001")["total"], 572)
        empty = self.remove("D0005")
        self.assertEqual((empty["total"], empty["version"], empty["restaurant_id"]), (0, 6, None))
        self.assertEqual(self.add("D0151")["restaurant_id"], "R007")

    def test_invalid_and_unavailable(self):
        for qty in (0, -1, True, 1.5, "2", 2147483648):
            self.add(status=422, quantity=qty)
        self.add(status=422, price=0)
        self.add(status=422, extra_allergens=["unknown"])
        self.add("D9999", 404)
        for dish, reason in (("D0301", "restaurant_closed"), ("D0026", "outside_city")):
            self.assertIn(reason, self.add(dish, 409)["detail"]["conflicts"])
        first = self.add()
        self.assertIn("mixed_restaurants", self.add("D0151", 409)["detail"]["conflicts"])
        self.assertEqual(self.view(), first)

    def test_profile_and_additional_guards(self):
        self.profile(diet="veg", allergens=["groundnut"])
        self.add("D0002", 409, requested_diet="nonveg")
        self.add("D0010", 409, extra_allergens=[])
        self.add("D0001", 409, requested_diet="jain")
        self.add("D0003", 409, extra_allergens=["tree nuts"])
        first = self.add("D0005", requested_diet="jain", extra_allergens=["gluten"])
        self.add("D0001", 409, requested_diet="nonveg")
        self.add("D0003", 409)
        self.assertEqual(self.view(), first)

    def test_profile_change_blocks_and_allows_repair(self):
        self.add("D0010")
        self.add("D0002")
        self.profile(diet="veg", allergens=["peanut"])
        blocked = self.view()
        self.assertTrue(blocked["blocked"])
        self.assertEqual(set(blocked["conflicts"]), {"diet_violation", "allergen:peanut"})
        self.add(status=409)
        self.change("D0002", 2, 409)
        self.assertTrue(self.remove("D0010")["blocked"])
        self.remove("D0002")
        self.assertFalse(self.add()["blocked"])
        self.profile(city="Mumbai")
        self.assertIn("outside_city", self.view()["conflicts"])

    def test_whole_cart_limits(self):
        first = self.add(quantity=2, max_total=686)
        self.assertTrue(first["above_default_budget"])
        self.assertFalse(first["blocked"])
        self.add("D0005", 409)
        self.change("D0001", 3, 409, max_total=5000)
        self.assertEqual(self.view(), first)
        self.assertIsNone(self.remove("D0001")["max_total"])
        self.add(status=409, max_total=342)
        self.assertFalse(self.add("D1354", quantity=20)["requires_extra_confirmation"])
        self.assertTrue(self.add("D1354")["requires_extra_confirmation"])

    def test_combined_high_value(self):
        self.assertFalse(self.add(quantity=5)["requires_extra_confirmation"])
        combined = self.add("D0005")
        self.assertEqual(combined["total"], 2001)
        self.assertTrue(combined["requires_extra_confirmation"])

    def test_owner_only(self):
        other = self.account(self.ids[1])
        first = self.add()
        self.assertEqual(self.client.get(CART).status_code, 401)
        self.add(status=422, user_id=str(self.ids[1]))
        self.assertEqual(self.client.get(CART, headers=other).json()["items"], [])
        self.assertEqual(self.client.delete(ITEMS + "/D0001", headers=other).status_code, 404)
        self.assertEqual(self.client.patch(ITEMS + "/D0001", headers=other,
                                           json={"quantity": 2}).status_code, 404)
        self.assertEqual(self.view(), first)

    def test_concurrent_first_add_and_stale_version(self):
        barrier = Barrier(2)

        def increment(_):
            barrier.wait(timeout=10)
            return self.add()["version"]

        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(sorted(pool.map(increment, range(2))), [1, 2])
        self.change("D0001", 5, 409, expected_version=1)
        self.assertEqual(self.view()["items"][0]["quantity"], 2)
        self.assertEqual(self.change("D0001", 5, expected_version=2)["version"], 3)

    def test_failure_after_flush_preserves_prior_cart(self):
        first = self.add()
        original = CartService.add

        def fail(service, body):
            original(service, body)
            raise sa.exc.SQLAlchemyError("private failure")

        with patch.object(CartService, "add", fail):
            self.assertEqual(self.add("D0005", 503, max_total=700), {"detail": "Service unavailable"})
        self.assertEqual(self.view(), first)
