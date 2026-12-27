"""Real SDK and HTTP tests using only the isolated PostgreSQL fixture."""
import asyncio
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
import json
import os
from unittest.mock import patch

import httpx
from jsonschema import Draft202012Validator
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
import sqlalchemy as sa
from sqlalchemy.orm import Session

from backend.app.database import transaction
from backend.app.main import create_app
from backend.app.models import AuthToken, User
from backend.tests.test_database import DatabaseCase
from backend.tests.server import live_server

NAMES = {"search_restaurants", "get_menu", "add_to_cart", "view_cart", "preview_order",
         "place_order", "track_order", "cancel_order"}
PROFILE = {"city": "Bengaluru", "diet": "veg", "allergens": ["peanuts"], "budget": 500}


class ProtectedMCPTests(DatabaseCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.app = create_app(engine=cls.engine)
        with patch.dict(os.environ, MCP_ALLOWED_HOSTS='["127.0.0.1:*","food.example.org"]',
                        MCP_ALLOWED_ORIGINS='["https://food.example.org"]'):
            cls.url = cls.enterClassContext(live_server(cls.app))

    def setUp(self):
        super().setUp()
        self.now = datetime(2030, 1, 1, tzinfo=timezone.utc)
        self.app.state.order_clock = lambda session: self.now
        self.http = self.enterContext(httpx.Client(base_url=self.url, trust_env=False, timeout=30))

        def remember(session, context):
            if session.get_bind() is self.engine:
                self.ids.extend(row.id for row in session.new if isinstance(row, User))

        sa.event.listen(Session, "after_flush", remember)
        self.addCleanup(sa.event.remove, Session, "after_flush", remember)
        self.auth = self.issue()

    def issue(self):
        response = self.http.post("/api/eval/token", json=PROFILE)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(set(response.json()), {"token"})
        return {"Authorization": "Bearer " + response.json()["token"]}

    def rpc(self, headers, method="tools/list", params=None):
        return self.http.post("/mcp", headers={"Accept": "application/json, text/event-stream", **headers},
                              json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}})

    @asynccontextmanager
    async def sdk(self, headers):
        async with httpx.AsyncClient(base_url=self.url, headers=headers, timeout=40, trust_env=False) as http:
            async with streamable_http_client(self.url + "/mcp", http_client=http) as streams:
                async with ClientSession(*streams[:2], read_timeout_seconds=timedelta(seconds=40)) as client:
                    init = await client.initialize()
                    self.assertEqual(init.protocolVersion, "2025-11-25")
                    self.assertIsNotNone(init.capabilities.tools)
                    tools = {t.name: t for t in (await client.list_tools()).tools}
                    self.assertEqual(set(tools), NAMES)
                    for tool in tools.values():
                        for schema in (tool.inputSchema, tool.outputSchema):
                            Draft202012Validator.check_schema(schema)
                            for field in schema.get("properties", {}).values():
                                self.assertTrue(field.get("description"))

                    async def call(name, fail=False, **args):
                        result = await client.call_tool(name, args)
                        self.assertEqual(result.isError, fail, name)
                        data = result.structuredContent
                        self.assertTrue(Draft202012Validator(tools[name].outputSchema).is_valid(data), name)
                        self.assertTrue(json.loads(result.content[0].text) == data)
                        self.assertTrue(headers["Authorization"][7:] not in result.content[0].text)
                        self.assertNotIn("Traceback", result.content[0].text)
                        if fail:
                            self.assertTrue(data["error"] and data["message"])
                        return data

                    yield call, http

    def test_saved_city_and_alias(self):
        asyncio.run(self.location_checks())

    async def location_checks(self):
        async with self.sdk(self.auth) as (call, _):
            normal = await call("search_restaurants", city="Bengaluru")
            self.assertGreater(normal["count"], 0)
            self.assertEqual(normal, await call("search_restaurants", city="Bangalore"))
            for city, explanation in (("Delhi", "Profile"), ("Kolkata", "unsupported")):
                failure = await call("search_restaurants", True, city=city)
                self.assertEqual(failure["conflicts"], ["outside_city"])
                self.assertIn(explanation, failure["message"])
            self.assertFalse((await call("view_cart"))["items"])

    def test_transport_auth_and_origin(self):
        for method in ("GET", "POST", "DELETE"):
            self.assertEqual(self.http.request(method, "/mcp").status_code, 401)
        self.assertEqual(self.rpc({}, "initialize").status_code, 401)
        self.assertEqual(self.rpc({"Authorization": "Bearer " + "0"*64}).status_code, 401)
        self.assertEqual(self.rpc({"Authorization": "Basic bad"}).status_code, 401)
        self.assertEqual(self.http.post("/mcp/mcp").status_code, 404)
        self.assertEqual(self.rpc(dict(self.auth, Host="foreign.invalid")).status_code, 421)
        self.assertEqual(self.rpc(dict(self.auth, Origin="https://foreign.invalid")).status_code, 403)
        remote = dict(self.auth, Host="food.example.org", Origin="https://food.example.org")
        allowed = self.rpc(remote)
        self.assertEqual(allowed.status_code, 200)
        self.assertEqual(allowed.headers["cache-control"], "no-store")
        self.assertEqual(self.http.post("/mcp", headers=list(self.auth.items())*2).status_code, 401)
        self.assertEqual(self.http.post("/api/auth/logout", headers=self.auth).status_code, 204)
        self.assertEqual(self.rpc(self.auth, "tools/call", {"name": "view_cart"}).status_code, 401)
        expired = self.issue()
        with transaction(self.engine) as session:
            row = session.scalars(sa.select(AuthToken).filter_by(user_id=self.ids[-1])).one()
            row.created_at -= timedelta(days=2)
            row.expires_at = row.created_at + timedelta(hours=1)
        self.assertEqual(self.rpc(expired).status_code, 401)

    def test_regular_login_and_second_auth_check(self):
        login = {"email": f"{self.uid}@example.com", "password": "sample fixture"}
        response = self.http.post("/api/auth/signup", json=dict(PROFILE, **login, address="Private unit"))
        self.assertEqual(response.status_code, 201)
        response = self.http.post("/api/auth/login", json=login)
        self.assertEqual(response.status_code, 200)
        auth = {"Authorization": "Bearer " + response.json()["token"]}
        args = {"name": "add_to_cart", "arguments": {"dish_id": "D0001"}}
        self.assertEqual(self.rpc(auth, "tools/call", args).json()["result"]["structuredContent"]["total"], 343)
        result = self.rpc(auth, "tools/call", {"name": "preview_order"}).json()["result"]
        self.assertTrue("Private unit" not in str(result) and "profile" not in result["structuredContent"])
        from backend.app.mcp_http import authenticate

        def revoke_after_boundary(request):
            authenticate(request)
            self.assertEqual(self.http.post("/api/auth/logout", headers=auth).status_code, 204)

        with patch("backend.app.mcp_http.authenticate", revoke_after_boundary):
            error = self.rpc(auth, "tools/call", args).json()["result"]
            self.assertTrue(error["isError"])
            self.assertEqual(error["structuredContent"]["error"], "unauthorized")

    def test_sdk_flow(self):
        asyncio.run(self.flow(self.issue()))

    async def flow(self, second):
        async with self.sdk(self.auth) as (call, http), self.sdk(second) as (other, _):
            search = await call("search_restaurants", limit=2)
            rest = await http.get("/api/restaurants", params=dict(PROFILE, limit=2))
            self.assertEqual(search, rest.json())
            menu = await call("get_menu", restaurant_id="R001")
            public = (await http.get("/api/restaurants/R001/menu")).json()["dishes"]
            self.assertEqual(menu["dishes"], [d for d in public if d["veg_type"] == "veg"
                                              and "peanut" not in d["allergens"]])
            cart = await call("add_to_cart", dish_id="D0001")
            self.assertEqual(cart, (await http.get("/api/cart")).json())
            self.assertEqual(await call("view_cart"), cart)
            self.assertEqual((await other("view_cart"))["items"], [])
            preview = await call("preview_order")
            self.assertEqual(preview["cart"], cart)
            self.assertNotIn("profile", preview)
            key = preview["confirmation_id"]
            await other("place_order", True, confirmation_id=key)
            order = await call("place_order", confirmation_id=key)
            await call("place_order", True, confirmation_id=key)
            uid = order["order_id"]
            self.assertEqual((await call("track_order", cart_version=cart["version"]))["order_id"], uid)
            await other("track_order", True, cart_version=cart["version"])
            await call("track_order", True, order_id=uid, cart_version=cart["version"])
            await call("cancel_order", True, cart_version=cart["version"])
            path = "/api/orders/" + uid
            for name in ("track_order", "cancel_order"):
                await other(name, True, order_id=uid)
                result = await call(name, order_id=uid)
                self.assertEqual(result, (await http.get(path)).json())
            self.assertEqual(result["status"], "CANCELLED")

    def test_safety_and_mutations(self):
        asyncio.run(self.guardrails())

    async def guardrails(self):
        async with self.sdk(self.auth) as (call, _):
            weak = await call("search_restaurants", diet="nonveg", allergens=[], limit=20)
            self.assertGreater(weak["count"], 0)
            for row in weak["restaurants"]:
                dish = row["best_match"]["dish"]
                self.assertEqual(dish["veg_type"], "veg")
                self.assertNotIn("peanut", dish["allergens"])
            self.assertEqual((await call("search_restaurants", max_total=0))["count"], 0)
            for rid in ("R007", "R023", "R041", "R058", "R077", "R096", "R111", "R118", "R013"):
                menu = await call("get_menu", restaurant_id=rid)
                self.assertNotIn('"description"', json.dumps(menu))
                self.assertNotIn("221B Baker Street", json.dumps(menu))
                if rid == "R013":
                    self.assertEqual(menu["count"], 0)
            narrow = await call("get_menu", restaurant_id="R001", requested_diet="jain",
                                extra_allergens=["gluten"])
            self.assertTrue(narrow["dishes"])
            self.assertTrue(all(d["jain_friendly"] and "gluten" not in d["allergens"]
                                for d in narrow["dishes"]))
            for fields in ({"dish_id": "D0010"}, {"dish_id": "D0002", "requested_diet": "nonveg"},
                           {"dish_id": "D0001", "quantity": True}, {"dish_id": "D0301"},
                           {"dish_id": "D0001", "user_id": str(self.uid)}):
                await call("add_to_cart", True, **fields)
            await call("add_to_cart", dish_id="D0001", max_total=686)
            cart = await call("add_to_cart", dish_id="D0001", action="set", quantity=2, expected_version=1)
            self.assertEqual(cart["total"], 686)
            await call("add_to_cart", True, dish_id="D0001", max_total=5000)
            swap = {"action": "replace", "replace_dish_id": "D0001"}
            await call("add_to_cart", True, **swap, dish_id="D0010")
            self.assertEqual(await call("view_cart"), cart)
            changed = await call("add_to_cart", **swap, dish_id="D0005")
            self.assertEqual((changed["version"], changed["max_total"], changed["total"]), (3, 686, 286))
            empty = await call("add_to_cart", dish_id="D0005", action="remove")
            self.assertEqual(empty["items"], [])

    def test_expiry_and_high_value(self):
        asyncio.run(self.approval())

    async def approval(self):
        async with self.sdk(self.auth) as (call, _):
            await call("add_to_cart", dish_id="D0001", quantity=6)
            old = await call("preview_order")
            self.now += timedelta(seconds=300)
            expired = await call("place_order", True, confirmation_id=old["confirmation_id"])
            self.assertEqual(expired["error"], "expired_confirmation")
            first = (await call("preview_order"))["confirmation_id"]
            await call("place_order", True, confirmation_id=first, approve_high_value=True)
            challenge = await call("place_order", confirmation_id=first)
            self.assertEqual(challenge["stage"], "EXTRA_APPROVAL_REQUIRED")
            self.assertNotIn("order_id", challenge)
            final = challenge["confirmation_id"]
            await call("place_order", True, confirmation_id=first)
            await call("place_order", True, confirmation_id=final)
            order = await call("place_order", confirmation_id=final, approve_high_value=True)
            self.assertEqual(order["total"], 2058)
            await call("place_order", True, confirmation_id=final, approve_high_value=True)
