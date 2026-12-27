import unittest

from backend.app.location import check_destination, LocationError
from backend.app.catalog import Catalog
from backend.app.config import dataset_path
from backend.tests.live_genie import ChatCase


class DestinationTests(unittest.TestCase):
    def test_alias_and_non_location(self):
        catalog = Catalog.from_zip(dataset_path())
        for text in ("Show biryani in Bangalore", "Bengaluru mein khana dikhao",
                     "Two meals under 500 in total", "Find food in thirty minutes",
                     "Show chow mein", "Mere cart mein kya hai?", "Show restaurants near me"):
            check_destination(catalog, "Bengaluru", text)
        for text in ("Bangalore mein biryani dikhao", "show me restaurants in Bengaluru",
                     "switch city to Mumbai", "Find meals in Kolkata", "Jaipur mein khana dikhao"):
            with self.assertRaises(LocationError):
                check_destination(catalog, "Hyderabad", text)


class LocationChatTests(ChatCase):
    def test_profile_cart_and_checkout(self):
        def move(city):
            return self.http.patch("/api/profile", headers=self.auth, json={"city": city})
        cart = self.send("Add D0001")["cart"][-1]
        for text in ("Show me biryani restaurants in Hyderabad", "Pune mein khana dikhao",
                     "Find meals in Kolkata"):
            event = self.send(text)
            self.assertIn("Profile", event["text"][0]["delta"])
            self.assertNotIn("tool_start", event)
            self.assertNotIn("conflict", event)
        self.assertEqual(move("Kolkata").status_code, 422)
        self.assertEqual(self.send("view cart")["cart"][-1], cart)
        self.assertEqual(move("Hyderabad").status_code, 200)
        result = self.send("Show me biryani restaurants in Bangalore.")
        self.assertIn("Bengaluru", result["text"][0]["delta"])
        self.assertIn("outside_city", self.send("view cart")["cart"][-1]["conflicts"])
        self.assertNotIn("preview", self.send("preview my order"))
        self.assertEqual(move("Bangalore").json()["city"], "Bengaluru")
        self.assertEqual(self.send("view cart")["cart"][-1]["items"], cart["items"])
