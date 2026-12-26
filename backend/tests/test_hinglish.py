"""Exercise the real isolated chat adapter without any translation requests."""
import unittest

from backend.app.hinglish import route
from backend.app.genie_policy import Clarify, Message, extract, search_args
from backend.tests.live_genie import ChatCase


class Language(unittest.TestCase):
    def test_constraints(self):
        limits = {}
        for phrase in ("Bhai, ₹300 ke andar kuch spicy veg khana chahiye.",
                       "Peanuts bilkul nahi hona chahiye.", "30 minute ke andar delivery chahiye."):
            text, _ = route(phrase, {})
            extract(limits, Message(message=text))
        self.assertEqual(limits, dict(max_total=300, max_eta=30, requested_diet="veg",
                                      extra_allergens=["peanut"]))
        mild, _ = route("Kuch kam spicy dikhao.", {})
        self.assertEqual(search_args({}, mild, [])["max_spice"], 2)

    def test_ambiguous(self):
        for phrase in ("Haan", "Haan, order confirm karo?", "Haan, order confirm karo mat",
                       "Isko add karo", "Mera order cancel mat karo", "Peanuts aur dairy nahi"):
            with self.assertRaises(Clarify):
                route(phrase, {"choices": [{}, {}]})

    def test_english(self):
        for phrase in ("yes", "Add chow mein", "Make it two", "Do not add D0001", "Find Jain meals under 300"):
            self.assertEqual(route(phrase, {}), (phrase, None))


class Conversation(ChatCase):
    def setUp(self):
        super().setUp()
        self.app.state.genie_model = lambda *_: self.fail("Unexpected provider call")

    def test_browse(self):
        event = self.send("Bhai, ₹300 ke andar kuch spicy veg khana chahiye.")
        result = event["results"][0]
        self.assertEqual(result["filters"]["min_spice"], 3)
        self.assertEqual(result["filters"]["max_total"], 300)
        self.assertTrue(result["restaurants"])
        self.assertIn("mein", event["text"][0]["delta"])
        self.assertIn("results", self.send("Peanuts bilkul nahi hona chahiye."))
        self.assertIn("results", self.send("Kuch kam spicy dikhao."))
        other = self.send("Paneer ki jagah kuch aur dikhao.")["results"][0]
        for row in other["restaurants"]:
            self.assertNotIn("paneer", row["best_match"]["dish"]["name"].lower())
        jain = self.send("Mujhe Jain khana dikhao.")["results"][0]
        self.assertEqual(jain["filters"]["requested_diet"], "jain")
        eta = self.send("30 minute ke andar delivery chahiye.")["results"][0]
        self.assertEqual(eta["filters"]["max_eta"], 30)

    def test_menu(self):
        self.send("Restaurants dikhao")
        menu = self.send("Pehla restaurant ka menu dikhao")["results"][0]
        self.assertTrue(menu["dishes"])
        self.assertNotIn("tool_start", self.send("Isko add karo"))
        cart = self.send("Pehla add karo")["cart"][-1]
        self.assertEqual(cart["items"][0]["dish_id"], menu["dishes"][0]["id"])
        self.assertEqual(self.send("Isko do kar do.")["cart"][-1]["items"][0]["quantity"], 2)
        self.assertEqual(self.send("Mere cart mein kya hai?")["cart"][-1],
                         self.send("Total kitna hua?")["cart"][-1])

    def test_refusal(self):
        self.send("Add D0001")
        for answer in ("Haan", "Nahi, order mat karo.", "Haan, order confirm karo?"):
            preview = self.send("Order preview dikhao")["preview"][0]
            self.assertNotIn("order", self.send(answer, reply_to=preview["reply_to"]))
        self.assertNotIn("order", self.send("Haan, order confirm karo."))
        self.assertEqual(self.http.get("/api/orders", headers=self.auth).json(), [])

    def test_checkout(self):
        self.send("Add six D0001")
        first = self.send("Checkout dikhao")["preview"][0]
        yes = "Haan, order confirm karo."
        extra = self.send(yes, reply_to=first["reply_to"])
        self.assertNotIn("order", extra)
        second = extra["preview"][0]
        self.assertEqual(second["stage"], "EXTRA_APPROVAL_REQUIRED")
        placed = self.send(yes, reply_to=second["reply_to"])["order"][0]
        self.assertEqual(placed["total"], 2058)
        tracked = self.send("Mera order kahan hai?")["order"][0]
        self.assertEqual(tracked["order_id"], placed["order_id"])
        self.assertEqual(self.send("Mera order cancel karo")["order"][0]["status"], "CANCELLED")

    def test_swap(self):
        self.send("Add D0001")
        cart = self.send("Isko kam spicy se replace karo")["cart"][-1]
        self.assertLess(cart["items"][0]["spice_level"], 4)
