"""Module 8B. Local deterministic and mocked transport checks only."""
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch

import httpx2
from google.genai import errors
from pydantic import ValidationError

from backend.app.genie import Agent
from backend.app.genie_model import Gemini, GenieSettings, retry_delay
from backend.app.genie_policy import Clarify, alternate_search, explicit_action, search_args
from backend.app.mcp_http import tool_list


class RoutingTests(unittest.TestCase):
    def test_standalone_selection_only(self):
        state = {"choices": [{"id": "D0007"}]}
        self.assertEqual(explicit_action("Please add 3 of D0007 to my cart.", state),
                         ("add_to_cart", {"dish_id": "D0007", "quantity": 3}))
        for unsafe in ("Don't add D0007", "if cheap add D0007", "add D0007 and D0001",
                       "add D0007 without gluten", "add D0001", "add 0 of D0007", "add D0007?"):
            self.assertIsNone(explicit_action(unsafe, state))

    def test_reference_requires_unique_line(self):
        lines = []
        state = {"cart": {"items": lines}}
        with self.assertRaises(Clarify):
            explicit_action("set that to four", state)
        lines.append({"dish_id": "D0001", "quantity": 1})
        self.assertEqual(explicit_action("set that to four", state)[1]["quantity"], 4)
        self.assertEqual(explicit_action("swap it for 2 of D0007", state)[1],
                         dict(action="replace", quantity=2, dish_id="D0007", replace_dish_id="D0001"))
        lines.append({"dish_id": "D0007", "quantity": 2})
        with self.assertRaises(Clarify):
            explicit_action("remove it", state)
        self.assertEqual(explicit_action("remove D0007", state)[1]["action"], "remove")

    def test_category_plural_and_limits(self):
        caps = dict(max_total=399, max_eta=20, requested_diet="jain", allergens=["peanut"])
        self.assertEqual(search_args(dict(caps, dish_query="dessert"), "Find a dessert", {"Desserts"}),
                         dict(caps, cuisine="Desserts"))
        self.assertEqual(alternate_search(dict(caps, dish_query="dosas"), {"plain dosa"}),
                         dict(caps, dish_query="dosa"))
        self.assertIsNone(alternate_search(dict(caps, dish_query="unknowns"), {"plain dosa"}))
        self.assertEqual(search_args(caps, "Spicy food, no peanuts", set())["min_spice"], 3)

    def test_retry_after_and_fallback_allowlist(self):
        with self.assertRaises(ValidationError):
            GenieSettings(_env_file=None, gemini_fallback_models=["unverified"])
        self.assertIsNone(retry_delay(errors.APIError(403, {}), 0))
        response = SimpleNamespace(headers={"Retry-After": "45"})
        self.assertIsNone(retry_delay(errors.APIError(429, {}, response), 0))
        response.headers["Retry-After"] = "7"
        self.assertGreaterEqual(retry_delay(errors.APIError(429, {}, response), 0), 7)


class RecoveryTests(unittest.IsolatedAsyncioTestCase):
    async def test_sdk2_timeout_and_fallback_no_secrets(self):
        settings = GenieSettings(_env_file=None, gemini_model="gemini-3.8-flash", gemini_api_key="private",
                                 gemini_fallback_models=["gemini-3.1-flash-lite"])
        model = Gemini(settings, tool_list(), {})
        metrics = {"model_calls": 0}
        with patch("backend.app.genie_model.genai.Client") as client, patch(
                "backend.app.genie_model.asyncio.sleep", new_callable=AsyncMock):
            sdk = client.return_value.aio.__aenter__.return_value
            async def stream():
                if False:
                    yield None
            sdk.models.generate_content_stream = AsyncMock(side_effect=[httpx2.ReadTimeout("private"), stream()])
            await model.step(metrics, self.fail)
            self.assertEqual([c.kwargs["model"] for c in sdk.models.generate_content_stream.await_args_list],
                             ["gemini-3.8-flash", "gemini-3.1-flash-lite"])
            self.assertEqual(metrics["model_calls"], 2)
            self.assertNotIn("private", str(metrics))

    async def test_interrupted_write_refreshes_without_replay(self):
        from backend.app.genie_policy import Message
        for name in ("place_order", "add_to_cart", "cancel_order"):
            turn = SimpleNamespace(context={}, pending=None)
            client = AsyncMock()
            client.call_tool.side_effect = [TimeoutError(), SimpleNamespace(isError=False, structuredContent={})]
            agent = Agent(turn, client, SimpleNamespace(gemini_api_key=None), self.fail,
                          lambda *_: None, {"tool_calls": 0})
            with self.assertRaises(TimeoutError):
                await agent.tool(name, {})
            await agent.run(Message(message="yes"))
            self.assertEqual([c.args[0] for c in client.call_tool.await_args_list], [name, "view_cart"])
            self.assertIsNone(turn.pending)

