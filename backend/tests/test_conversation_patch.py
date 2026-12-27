"""Regression cases from customer acceptance. Real isolated HTTP, no provider dependency."""
import unittest

from backend.app import hinglish
from backend.app.genie_policy import Clarify, budget_command, search_args, simple_search
from backend.tests.live_genie import ChatCase


class RoutingTests(unittest.TestCase):
    def test_discovery_keeps_meaningful_terms(self):
        self.assertTrue(simple_search("Show me tasty veg food in Hyderabad", {"Hyderabad"}))
        for text in ("Mujhe masala dosa dikhao", "Bhai, Chinese khana dikhao",
                     "Mujhe South Indian veg khana dikhao"):
            query, _ = hinglish.route(text, {})
            self.assertFalse(simple_search(query))
        args = search_args({"dish_query": "dosa", "cuisine": "veg"}, "veg dosa", {"South Indian"})
        self.assertEqual(args, {"dish_query": "dosa"})
        self.assertEqual(search_args({"cuisine": "Chinese"}, "Chinese", {"Chinese"})["cuisine"], "Chinese")

    def test_only_standalone_budget_edits(self):
        for text in ("don't change my budget to 800", "raise the budget by 200",
                     "set limit to 500 or 700", "change my profile budget to 600",
                     "increase budget to 900 and add another", "set budget to 0.50",
                     "change budget to -25", "set limit to 2000?", "change my budget"):
            with self.subTest(text=text), self.assertRaises(Clarify):
                budget_command(text)
        self.assertIsNone(budget_command("Make it two"))
        self.assertIsNone(budget_command("Show meals under 500"))
        self.assertEqual(budget_command("Please raise the cart budget to Rs. 1,200")[1], 1200)

    def test_missing_reference(self):
        for text in ("add the second one", "Dusra wala cart me add karo", "pehla wala",
                     "first one", "pehla wala add kar do?"):
            with self.subTest(text=text), self.assertRaises(Clarify):
                hinglish.route(text, {})


class AcceptanceChat(ChatCase):
    def setUp(self):
        super().setUp()
        self.app.state.genie_model = lambda *_: self.fail("Unexpected model route")

    def cart(self):
        return self.http.get("/api/cart", headers=self.auth).raise_for_status().json()

    def profile(self):
        return self.http.get("/api/profile", headers=self.auth).raise_for_status().json()

    def say(self, text, **fields):
        events = self.send(text, **fields)
        self.assertNotIn("error", events)
        return "".join(piece["delta"] for piece in events["text"])

    def hyderabad(self):
        self.http.patch("/api/profile", headers=self.auth,
                        json={"city": "Hyderabad", "allergens": []}).raise_for_status()

    def test_parity_and_first(self):
        self.hyderabad()
        def search(text):
            self.cid = None
            return self.send(text)["results"][0]
        english = search("Show me tasty vegetarian meals within 500 rupees in Hyderabad.")
        hindi = search("Bhai, Hyderabad mein ₹500 ke andar kuch tasty veg khana dikhao.")
        self.assertEqual(hindi, english)
        self.assertGreater(hindi["count"], 0)
        self.assertEqual(hindi["filters"]["max_total"], 500)
        self.assertTrue(search("Mujhe veg khana dikhao.")["count"])
        latest = search("Bhai Hyderabad mein tasty veg khana 500 rupaye ke andar dikhao")
        item = self.send("Pehla wala cart mein add kar do.")["cart"][-1]["items"][0]
        self.assertEqual(item["dish_id"], latest["restaurants"][0]["best_match"]["dish"]["id"])

    def test_second_and_spice_filters(self):
        event = self.send("Bhai, 40 minute ke andar spicy veg khana dikhao")
        result = event["results"][0]
        self.assertEqual(result["filters"]["max_eta"], 40)
        self.assertEqual(result["filters"]["min_spice"], 3)
        expected = result["restaurants"][1]["best_match"]["dish"]["id"]
        self.assertEqual(self.send("Add the second one to my cart")["cart"][-1]["items"][0]["dish_id"], expected)
        self.send("Remove it")
        self.assertEqual(self.send("Dusra wala cart me add karo")["cart"][-1]["items"][0]["dish_id"], expected)

    def test_reported_limit_and_quantity(self):
        self.hyderabad()
        original = self.profile()
        self.send("Add D0230", constraints={"max_total": 499})
        before = self.cart()
        self.assertEqual((before["items"][0]["name"], before["total"]), ("Idli Sambar", 272))
        answer = self.say("Isko do kar do.")
        self.assertIn("₹544", answer)
        self.assertIn("₹499", answer)
        self.assertEqual(self.cart(), before)
        updated = self.send("change limit to 1000", cart_version=before["version"])["cart"][-1]
        self.assertEqual(updated, self.cart())
        self.assertEqual(updated["max_total"], 1000)
        self.assertEqual(updated["version"], before["version"] + 1)
        self.assertEqual(self.send("Isko do kar do.")["cart"][-1]["total"], 544)
        self.assertIn("₹544", self.say("Lower order budget to ₹500"))
        self.assertEqual(self.cart()["max_total"], 1000)
        self.assertEqual(self.send("Reduce the budget to ₹600")["cart"][-1]["max_total"], 600)
        self.assertEqual(self.send("Increase my current order budget to ₹1000.")["cart"][-1]["max_total"], 1000)
        self.assertEqual(self.profile(), original)

    def test_budget_cannot_authorize_or_remove_restrictions(self):
        self.send("Add D0001", constraints={"max_total": 499, "extra_allergens": ["peanut"],
                                            "requested_diet": "veg", "max_eta": 90})
        before = self.cart()
        self.assertIn("minutes", self.say("change limit to 3000"))
        self.assertEqual(self.cart(), before)
        self.assertIn("changed", self.say("Set budget to 3000", cart_version=0))
        self.assertEqual(self.cart(), before)
        updated = self.send("Budget 3000 kar do")["cart"][-1]
        for key in ("items", "extra_allergens", "requested_diet", "max_eta"):
            self.assertEqual(updated[key], before[key])
        for key in ("D0002", "D0010"):
            self.assertIn("conflict", self.send("Add " + key))
        self.assertEqual(self.send("Make it six")["cart"][-1]["total"], 2058)
        next_preview = self.send("Preview my order")["preview"][0]
        extra = self.send("yes", reply_to=next_preview["reply_to"])
        self.assertEqual(extra["preview"][0]["stage"], "EXTRA_APPROVAL_REQUIRED")
        self.assertNotIn("order", extra)

    def test_preview_invalidation_and_ambiguous_edits(self):
        self.send("Add D0001", constraints={"max_total": 400})
        preview = self.send("Preview my order")["preview"][0]
        self.assertEqual(self.send("Set order budget to 800", reply_to=preview["reply_to"])["cart"][-1]["max_total"], 800)
        self.assertNotIn("order", self.send("yes", reply_to=preview["reply_to"]))
        before = self.cart()
        for text in ("increase the limit", "change budget to 500 and confirm", "change budget to 600 or 700"):
            self.assertIn("?", self.say(text))
            self.assertEqual(self.cart(), before)
        self.assertEqual(self.send("Make it two")["cart"][-1]["total"], 686)

    def test_direct_approval_cannot_survive_a_budget_round_trip(self):
        def call(tool, **args):
            response = self.http.post("/mcp", headers={
                **self.auth, "Accept": "application/json, text/event-stream",
            }, json={"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                     "params": {"name": tool, "arguments": args}})
            return response.raise_for_status().json()["result"]["structuredContent"]

        self.send("Add D0001", constraints={"max_total": 499})
        approval = call("preview_order")
        self.send("Please raise the cart budget to Rs. 1,200")
        self.send("Set the order budget to 499")
        self.assertEqual(self.cart()["version"], approval["cart"]["version"] + 2)
        denied = call("place_order", confirmation_id=approval["confirmation_id"])
        self.assertEqual(denied["error"], "stale_confirmation")
        self.assertEqual(self.http.get("/api/orders", headers=self.auth).json(), [])
