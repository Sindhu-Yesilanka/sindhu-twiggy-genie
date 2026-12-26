"""Explicit opt-in provider smoke test. Excluded from normal discovery."""
import json
import unittest

import httpx
import sqlalchemy as sa
from sqlalchemy.orm import Session

from backend.app.main import create_app
from backend.app.models import User
from backend.tests.test_database import DatabaseCase
from backend.tests.server import live_server


class ChatCase(DatabaseCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.app = create_app(engine=cls.engine)
        cls.url = cls.enterClassContext(live_server(cls.app))
        cls.app.state.genie_settings.genie_mcp_url = cls.url + "/mcp"

    def setUp(self):
        super().setUp()
        self.http = self.enterContext(httpx.Client(base_url=self.url, timeout=130, trust_env=False))

        def remember(session, context):
            if session.get_bind() is self.engine:
                self.ids.extend(row.id for row in session.new if isinstance(row, User))

        sa.event.listen(Session, "after_flush", remember)
        self.addCleanup(sa.event.remove, Session, "after_flush", remember)
        self.auth = self.issue()
        self.cid = None

    def issue(self):
        response = self.http.post("/api/eval/token", json={
            "city": "Bengaluru", "diet": "veg", "allergens": ["peanut"], "budget": 500})
        self.assertEqual(response.status_code, 200)
        return {"Authorization": "Bearer " + response.json()["token"]}

    def send(self, text, **fields):
        events = {}
        with self.http.stream("POST", "/api/chat", headers=self.auth,
                              json=dict(message=text, conversation_id=self.cid, **fields)) as response:
            self.assertEqual(response.status_code, 200)
            self.assertIn("text/event-stream", response.headers["content-type"])
            for line in response.iter_lines():
                if line.startswith("event: "):
                    kind = line[7:]
                if line.startswith("data: "):
                    self.assertTrue(self.auth["Authorization"][7:] not in line)
                    self.assertTrue("confirmation_id" not in line and "Traceback" not in line)
                    events.setdefault(kind, []).append(json.loads(line[6:]))
        self.cid = events["conversation"][0]["conversation_id"]
        self.assertIn("done", events)
        return events


class LiveGemini(ChatCase):
    def test_live(self):
        for text, expected in [
            ("Find dosa in Bengaluru under 500 rupees, no peanuts, within 50 minutes.", "search_restaurants"),
            ("Please add one D0001 to my cart.", "add_to_cart"),
            ("Show me the order preview for checkout.", "preview_order"),
        ]:
            events = self.send(text)
            names = [e["name"] for e in events.get("tool_start", [])]
            print("events", list(events), "tools", names, "metrics", events.get("metrics"), flush=True)
            self.assertFalse("error" in events)
            self.assertIn(expected, names)
            metrics = events["metrics"][0]["turn"]
            if expected == "search_restaurants" or metrics["model_calls"]:
                self.assertGreater(metrics["total_tokens"], 0)
            if expected == "preview_order":
                self.assertEqual(metrics["model_calls"], 0)
            if expected == "search_restaurants":
                self.assertIn("results", events)
            else:
                cart = events["cart"][-1]
                self.assertEqual(cart["max_total"], 499)
                self.assertEqual(cart["max_eta"], 50)
                self.assertIn("peanut", cart["extra_allergens"])
            self.assertNotIn("order", events)
        preview = events["preview"][0]
        placed = self.send("yes", reply_to=preview["reply_to"])
        print("approval tools", [e["name"] for e in placed.get("tool_start", [])],
              "metrics", placed.get("metrics"), flush=True)
        self.assertEqual(placed["metrics"][0]["turn"]["model_calls"], 0)
        self.assertEqual(placed["order"][0]["total"], preview["cart"]["total"])
        self.assertFalse(placed["cart"][-1]["items"])


if __name__ == "__main__":
    unittest.main()
