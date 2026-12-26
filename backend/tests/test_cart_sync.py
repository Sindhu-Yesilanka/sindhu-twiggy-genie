"""Mixed REST and authenticated MCP flows, plus failed-response simulations."""
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock
from uuid import uuid4

from backend.app.genie import Agent
from backend.app.genie_policy import Clarify, Message
from backend.app.mcp_http import tool_list
from backend.tests.live_genie import ChatCase


class MixedCart(ChatCase):
    def setUp(self):
        super().setUp()
        self.app.state.genie_model = lambda *_: self.fail("Unexpected model call")

    def test_ui_changes_then_new_and_existing_chat(self):
        path = "/api/cart/items"
        self.http.post(path, headers=self.auth, json={"dish_id": "D0001"}).raise_for_status()
        self.assertFalse(self.send("Remove it")["cart"][-1]["items"])
        self.send("Add D0001")
        self.http.delete(path + "/D0001", headers=self.auth).raise_for_status()
        empty = self.send("Make it two")
        self.assertFalse(empty["cart"][-1]["items"])
        self.assertIn("empty", empty["text"][0]["delta"])
        self.send("Add D0001")
        self.send("Add D0007")
        multiple = self.send("Remove it")
        self.assertEqual(len(multiple["cart"][-1]["items"]), 2)
        self.assertEqual([t["name"] for t in multiple["tool_start"]], ["view_cart"])
        self.http.delete(path + "/D0001", headers=self.auth).raise_for_status()
        ambiguous = self.send("Remove it")
        self.assertEqual(ambiguous["cart"][-1]["items"][0]["dish_id"], "D0007")
        swapped = self.send("Swap D0007 for D0001")
        self.assertEqual(swapped["cart"][-1]["total"], 343)
        self.assertEqual(swapped["metrics"][0]["turn"]["model_calls"], 0)

    def test_limits_bound_to_ui_and_approval(self):
        self.send("Add D0001")
        preview = self.send("Preview my order")["preview"][0]
        changed = self.send("yes", reply_to=preview["reply_to"], constraints={"max_total": 500})
        self.assertNotIn("order", changed)
        self.assertIn("fresh preview", changed["text"][0]["delta"])
        path = "/api/cart/items/D0001"
        params = {"conversation_id": self.cid}
        blocked = self.http.patch(path, params=params, headers=self.auth, json={"quantity": 2})
        self.assertEqual(blocked.status_code, 409)
        self.assertIn("budget_exceeded", blocked.json()["detail"]["conflicts"])
        self.http.post("/api/cart/items", headers=(other := self.issue()),
                       json={"dish_id": "D0001"}).raise_for_status()
        denied = self.http.patch(path, params=params, headers=other, json={"quantity": 2})
        self.assertEqual(denied.status_code, 404)
        self.assertEqual(self.send("View cart")["cart"][-1]["total"], 343)


def result(data, failed=False):
    return SimpleNamespace(isError=failed, structuredContent=data)


class Recovery(unittest.IsolatedAsyncioTestCase):
    async def test_interrupted_preview_requires_new_request(self):
        cart = dict(version=5, items=[dict(quantity=2, name="Pav Bhaji", dish_id="D1702")],
                    total=228, eta_minutes=20, blocked=False)
        fresh = dict(cart=cart, confirmation_id="private", stage="CONFIRM", expires_at="later")
        agent = self.agent([result(cart), TimeoutError(), result(cart), result(fresh)])
        request = Message(message="Show me the order preview for checkout.")
        with self.assertRaises(TimeoutError):
            await agent.run(request)
        self.assertIsNone(agent.turn.pending)
        with self.assertRaisesRegex(Clarify, "fresh preview"):
            await agent.run(Message(message="yes"))
        self.assertEqual(self.client.call_tool.await_count, 2)
        await agent.run(request)
        self.client.list_tools.assert_not_awaited()
        self.assertEqual([c.args[0] for c in self.client.call_tool.await_args_list],
                         ["view_cart", "preview_order"] * 2)
        self.assertEqual(agent.turn.pending["version"], 5)

    async def test_preview_race_does_not_issue_reply(self):
        cart = dict(version=5, items=[{}], total=500, eta_minutes=20, blocked=False)
        agent = self.agent([result(cart), result(dict(cart=dict(cart, version=6)))])
        with self.assertRaisesRegex(Clarify, "cart changed"):
            await agent.run(Message(message="Preview my order"))
        self.assertIsNone(agent.turn.pending)

    def agent(self, responses):
        self.events = []
        self.client = AsyncMock()
        self.client.list_tools.return_value = SimpleNamespace(tools=tool_list())
        self.client.call_tool.side_effect = responses
        turn = SimpleNamespace(context={"cart": {"version": 4, "items": []}}, pending=None)
        return Agent(turn, self.client, SimpleNamespace(gemini_api_key=None), self.fail,
                     lambda name, data: self.events.append((name, data)), {"tool_calls": 0})

    async def test_write_race_refreshes_without_repeating_increment(self):
        current = dict(version=5, items=[], restaurant_id=None, total=0, eta_minutes=None, blocked=True)
        newer = dict(current, version=6)
        conflict = result({"error": "cart_conflict", "conflicts": ["stale_version"]}, True)
        agent = self.agent([result(current), conflict, result(newer)])
        with self.assertRaisesRegex(Clarify, "cart changed"):
            await agent.run(Message(message="Add D0001"))
        calls = self.client.call_tool.await_args_list
        self.assertEqual([c.args[0] for c in calls], ["view_cart", "add_to_cart", "view_cart"])
        self.assertEqual(calls[1].args[1]["expected_version"], 5)
        self.assertEqual(agent.state["cart"], newer)

    async def test_interrupted_placement_and_cancellation(self):
        uid = str(uuid4())
        for name, lookup, status in (("place_order", {"cart_version": 4}, "PLACED"),
                                     ("cancel_order", {"order_id": uid}, "CANCELLED")):
            order = {"order_id": uid, "status": status}
            agent = self.agent([TimeoutError(), result({"items": []}), result(order)])
            with self.assertRaises(TimeoutError):
                await agent.tool(name, {"order_id": uid} if name == "cancel_order" else {})
            self.assertNotIn("order", [e for e, _ in self.events])
            await agent.run(Message(message="yes"))
            calls = self.client.call_tool.await_args_list
            self.assertEqual([c.args[0] for c in calls], [name, "view_cart", "track_order"])
            self.assertEqual(calls[-1].args[1], lookup)
            self.assertIn(("order", order), self.events)

    async def test_duplicate_add_from_old_page_is_read_only(self):
        agent = self.agent([result({"version": 5, "items": []})])
        with self.assertRaisesRegex(Clarify, "before adding more"):
            await agent.run(Message(message="Add D0001", cart_version=4))
        self.client.call_tool.assert_awaited_once_with("view_cart", {})

    async def test_unverified_placement_never_reports_success(self):
        agent = self.agent([TimeoutError(), result({"items": []}),
                            result({"error": "order_not_found"}, True)])
        with self.assertRaises(TimeoutError):
            await agent.tool("place_order", {})
        with self.assertRaisesRegex(Clarify, "couldn't verify"):
            await agent.run(Message(message="yes"))
        self.assertFalse(any(name == "order" for name, _ in self.events))
