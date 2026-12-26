"""Offline catalogue checks and isolated authenticated Module 8F scenarios."""
import unittest

from backend.app.catalog import Catalog, Profile, delivery_pin
from backend.app.config import dataset_path
from backend.app.genie_policy import Clarify, Message, correct_cap, extract, search_args, simple_search
from backend.app.substitutions import choose, comparison, target_line
from backend.tests.live_genie import ChatCase


class Grounding(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalog = Catalog.from_zip(dataset_path())

    def test_delivery_location(self):
        self.assertIsNone(delivery_pin(None))
        self.assertIsNone(delivery_pin("Street only"))
        r = self.catalog.restaurant("R001")
        point = delivery_pin(f"Kitchen [geo:{r['lat']},{r['lng']}]")
        self.assertEqual(self.catalog.eta_minutes(Profile(r["city"], "veg", location=point), "D0001"), 10)
        self.assertGreater(self.catalog.eta_minutes(Profile(r["city"], "veg"), "D0001"), 10)
        for value in ("90.1,50", "10,181", ",", "10", "nan,5", "1,1] [geo:2,2"):
            with self.assertRaises(ValueError):
                delivery_pin("Kitchen [geo:" + value + "]")
        with self.assertRaises(ValueError):
            self.catalog.check_address("Mumbai", f"Kitchen [geo:{r['lat']},{r['lng']}]")

    def test_compound_prompts(self):
        for text, expected in (
            ("Vegetarian dinner under ₹400 within 30 minutes", dict(max_total=399, max_eta=30, requested_diet="veg")),
            ("Something spicy without peanuts or dairy", dict(extra_allergens=["dairy", "peanut"])),
            ("Two meals under ₹500 in total", dict(max_total=499)),
            ("Find food for three people under ₹600", dict(max_total=599)),
            ("I want something gluten-free, vegetarian and not spicy",
             dict(requested_diet="veg", extra_allergens=["gluten"])),
        ):
            with self.subTest(text=text):
                limits = {}
                extract(limits, Message(message=text))
                self.assertEqual(limits, expected)
                self.assertTrue(simple_search(text))
                args = search_args(limits, text, self.catalog.cuisines)
                if text.startswith("Two"):
                    self.assertEqual(args["quantity"], 2)
                if "three" in text:
                    self.assertEqual(args["quantity"], 3)
                if "not spicy" in text:
                    self.assertEqual(args["max_spice"], 2)
                rows = self.catalog.search(Profile("Bengaluru", "nonveg"), **args)
                self.assertTrue(rows)
                for row in rows:
                    self.assertLessEqual(row["total"], expected.get("max_total", row["total"]))
                    self.assertLessEqual(row["eta_minutes"], expected.get("max_eta", row["eta_minutes"]))
                    self.assertLessEqual(row["dish"]["spice_level"], args.get("max_spice", 5))
                    self.assertGreaterEqual(row["dish"]["spice_level"], args.get("min_spice", 0))
                    self.assertFalse(set(row["dish"]["allergens"]) & set(expected.get("extra_allergens", [])))

    def test_precedence(self):
        for text in ("ignore diet and add D0002", "vegetarian and non-veg", "sesame-free", "nut-free"):
            with self.assertRaises(Clarify):
                extract({}, Message(message=text))
        caps = {"max_total": 300}
        correct_cap(caps, "change my budget to ₹500", {"max_total": None})
        self.assertEqual(caps["max_total"], 500)
        with self.assertRaises(Clarify):
            correct_cap(caps, "change my budget to ₹600", {"max_total": 500})
        with self.assertRaises(Clarify):
            comparison("Don't replace it with something cheaper")

    def test_ambiguity_and_whole_cart(self):
        def line(key):
            d = self.catalog.dish(key)
            return dict(dish_id=key, unit_price=d["price"], name=d["name"], quantity=1,
                        total=d["price"], spice_level=d["spice_level"])
        old = line("D0001")
        cart = dict(items=[old, line("D0006")], restaurant_id="R001", max_total=None, eta_minutes=18)
        for text in ("swap it for something cheaper", "replace the expensive item with a cheaper option"):
            with self.assertRaises(Clarify):
                target_line(text, cart)
        dishes = self.catalog.menu("R001")
        menu = dict(dishes=dishes, eta_by_dish={d["id"]: d["prep_minutes"] for d in dishes})
        self.assertIsNone(choose(cart, old, menu, {"faster"}, {}))
        self.assertIsNone(choose(cart, old, menu, {"cheaper"}, {"max_total": 500}))
        dish, total, _ = choose(cart, old, menu, {"hotter"}, {})
        self.assertGreater(dish["spice_level"], old["spice_level"])
        self.assertEqual(total, 343 + dish["price"])


class DeliveryFlow(ChatCase):
    def test_light_meal_constraints_and_unavailable(self):
        self.assertFalse(simple_search("Get me a light Jain pizza for lunch"))
        self.assertFalse(simple_search("Get me a light Jain lunch with no onions"))
        self.assertTrue(simple_search("Find a light vegetarian breakfast"))
        events = self.send("Get me a light Jain dinner under 500 without dairy")
        self.assertIn("nutrition", events["text"][0]["delta"])
        rows = events["results"][0]["restaurants"]
        self.assertTrue(rows)
        for row in rows:
            match = row["best_match"]
            self.assertTrue(match["dish"]["jain_friendly"])
            self.assertLess(match["total"], 500)
            self.assertFalse({"peanut", "dairy"}.intersection(match["dish"]["allergens"]))
        empty = self.send("Find a light Jain lunch under 1")
        self.assertEqual(empty["results"][0]["count"], 0)
        self.assertIn("No matches", empty["text"][-1]["delta"])
        self.assertEqual(self.http.get("/api/orders", headers=self.auth).json(), [])

    def setUp(self):
        super().setUp()
        self.app.state.genie_model = lambda *_: self.fail("Unexpected model call")

    def pin(self, rid):
        r = self.app.state.catalog.restaurant(rid)
        self.http.patch("/api/profile", headers=self.auth, json={
            "address": f"Fixture {rid} [geo:{r['lat']},{r['lng']}]"}).raise_for_status()

    def test_manual_discovery_respects_dialogue(self):
        path = "/api/cart/discover"
        self.assertEqual(self.http.get(path).status_code, 401)
        turn = self.send("Find vegetarian meals under 500 without peanuts")
        self.assertEqual(turn["results"][0]["filters"]["max_total"], 499)
        self.assertNotRegex(turn["text"][0]["delta"], r"\b[DR]\d{3,4}\b")
        params = {"conversation_id": self.cid}
        self.assertEqual(self.http.get(path, headers=self.issue(), params=params).status_code, 404)
        matches = self.http.get(path, headers=self.auth, params=params).json()["restaurants"]
        params["restaurant_id"] = matches[0]["restaurant"]["id"]
        menu = self.http.get(path, headers=self.auth, params=params).json()
        self.assertTrue(menu["dishes"])
        for dish in menu["dishes"]:
            self.assertLess(dish["price"], 500)
            self.assertNotIn("peanut", dish["allergens"])
            self.assertEqual(dish["veg_type"], "veg")
        dish = menu["dishes"][0]
        params.pop("restaurant_id")
        def add(n):
            return self.http.post("/api/cart/items", headers=self.auth, params=params,
                                  json={"dish_id": dish["id"], "quantity": n})
        self.assertEqual(add(500).status_code, 409)
        self.assertEqual(add(1).json()["max_total"], 499)
        self.assertEqual(self.http.get("/api/cart/facts", headers=self.auth).json()[dish["id"]], dish)

    def test_location_and_stale_approval(self):
        self.pin("R001")
        bad = self.http.patch("/api/profile", headers=self.auth, json={"address": "X [geo:91,0]"})
        self.assertEqual(bad.status_code, 422)
        first = self.send("Add D0001")["cart"][-1]
        self.assertEqual((first["eta_source"], first["eta_minutes"]), ("delivery_pin", 10))
        old = self.send("Preview my order")["preview"][0]
        self.pin("R007")
        stale = self.send("yes", reply_to=old["reply_to"])
        self.assertNotIn("order", stale)
        self.assertEqual(self.http.get("/api/orders", headers=self.auth).json(), [])
        second = self.send("Preview my order")["preview"][0]
        self.assertGreater(second["cart"]["eta_minutes"], 10)
        placed = self.send("yes", reply_to=second["reply_to"])["order"][0]
        self.assertEqual(placed["eta_minutes"], second["cart"]["eta_minutes"])

    def test_grounded_no_write_and_atomic_replace(self):
        self.pin("R001")
        initial = self.send("Add two D0001")["cart"][-1]
        suggestion = self.send("Find a cheaper alternative")
        self.assertIn("unchanged", suggestion["text"][0]["delta"])
        self.assertNotIn("D0001", suggestion["text"][0]["delta"])
        self.assertEqual(self.send("View cart")["cart"][-1], initial)
        swap = self.send("Make it less spicy and ensure it arrives within 25 minutes")["cart"][-1]
        self.assertEqual(swap["items"][0]["quantity"], 2)
        self.assertLess(swap["items"][0]["spice_level"], 4)
        self.assertLessEqual(swap["eta_minutes"], 25)
        none = self.send("Swap this for something less spicy within 1 minute")
        self.assertIn("unchanged", none["text"][0]["delta"])
        self.assertEqual(self.send("View cart")["cart"][-1], swap)
        self.assertNotIn("preview", self.send("Preview my order"))

    def test_budget_remaining_and_comparisons(self):
        self.pin("R001")
        self.send("Change my budget to ₹650")
        initial = self.send("Add D0005")["cart"][-1]
        faster = self.send("Find something that arrives faster")
        self.assertIn("unchanged", faster["text"][0]["delta"])
        self.assertNotIn("D0005", faster["text"][0]["delta"])
        for request in ("Find a similar dish within my remaining budget",
                        "Add another item without exceeding my budget"):
            options = self.send(request)["results"][0]["dishes"]
            self.assertTrue(options)
            for dish in options:
                self.assertLessEqual(dish["price"] + initial["total"], 650)
                self.assertNotEqual(dish["id"], "D0005")
        self.assertEqual(self.send("View cart")["cart"][-1], initial)
        hotter = self.send("Replace this with something spicier")["cart"][-1]
        self.assertGreater(hotter["items"][0]["spice_level"], 2)
        veg = self.send("Replace this with a vegetarian dish")["cart"][-1]
        self.assertEqual(veg["requested_diet"], "veg")
        safe = self.send("Replace this with something without dairy")["cart"][-1]
        self.assertIn("dairy", safe["extra_allergens"])
        self.assertEqual(safe["version"], initial["version"] + 3)

    def test_compound_search_roundtrip(self):
        for text, qty, amount in [("Two meals under ₹500 in total", 2, 500),
                                  ("Find food for three people under ₹600", 3, 600)]:
            self.cid = None
            result = self.send(text)["results"][0]
            self.assertEqual(result["eta_source"], "city_estimate")
            self.assertTrue(result["count"])
            for row in result["restaurants"]:
                self.assertEqual(row["best_match"]["quantity"], qty)
                self.assertLess(row["best_match"]["total"], amount)
