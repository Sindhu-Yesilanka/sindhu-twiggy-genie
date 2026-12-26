"""No database or Gemini calls. Drive real ASGI chunks and a controllable clock."""
import json
import os
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import patch

from fastapi import HTTPException
from fastapi.testclient import TestClient
from starlette.responses import Response

from backend.app.limits import Limits, MAX_BODY, RequestGuard
from backend.app.main import create_app
from deploy.render_app import runtime_settings


class AdmissionTests(TestCase):
    def setUp(self):
        self.now = 0
        self.app = create_app()
        self.limits = self.app.state.limits
        self.limits.clock = lambda: self.now
        self.http = TestClient(self.app)
        self.addCleanup(self.http.close)

    def test_public_limits_ignore_forwarding_and_recover(self):
        for path, count in [("/api/auth/signup", 5), ("/api/auth/login", 10),
                            ("/api/eval/token", 40)]:
            for i in range(count + 1):
                ip = f"192.0.2.{i}"
                response = self.http.post(path, json={}, headers={
                    "Forwarded": "for=" + ip, "X-Forwarded-For": ip,
                    "X-Real-IP": ip, "CF-Connecting-IP": ip})
                self.assertEqual(response.status_code, 429 if i == count else 422)
            self.assertEqual(response.headers["retry-after"], "60")
            self.now += 60
            self.assertEqual(self.http.post(path, json={}).status_code, 422)

    def test_profile_burst_then_sustained_cap_and_probes(self):
        path = "/api/eval/token"
        self.app.state.catalog = object()
        self.app.state.engine = object()
        self.app.state.auth = object()
        self.app.get("/ready")(lambda: {"ready": True})
        profile = {"city": "Bengaluru", "diet": "veg", "allergens": [], "budget": 500}
        with patch("backend.app.accounts.profile_fields", return_value=profile), patch(
                "backend.app.accounts.create_identity", return_value={"token": "a"*64}) as issue:
            for index in range(60):
                self.now = 0 if index < 40 else 60
                result = self.http.post(path, json=profile)
                self.assertEqual(result.status_code, 200)
                self.assertEqual(set(result.json()), {"token"})
            blocked = self.http.post(path, json=profile)
            self.assertEqual(blocked.status_code, 429)
            self.assertEqual(blocked.headers["retry-after"], "540")
            self.assertEqual(issue.call_count, 60)
            for probe in ("/health", "/ready"):
                self.assertEqual(self.http.get(probe).status_code, 200)
            self.now = 600
            self.assertEqual(self.http.post(path, json=profile).status_code, 200)

    def test_process_cap_and_memory_pressure(self):
        def attempt(i):
            try:
                self.limits.ingress({"method": "POST", "path": "/api/eval/token", "client": (str(i), 1)})
                return True
            except HTTPException as exc:
                self.assertEqual(exc.status_code, 429)
                return False
        with ThreadPoolExecutor(8) as pool:
            self.assertEqual(sum(pool.map(attempt, range(120))), 80)
        limits = Limits(lambda: self.now)
        for i in range(2048):
            limits.admit(("token", i, 60, 60))
        with self.assertRaises(HTTPException):
            limits.admit(("token", 2048, 60, 60))
        self.assertEqual(len(limits.windows), 2048)
        self.now = 60
        limits.admit(("token", 2048, 60, 60))
        self.assertEqual(len(limits.windows), 1)

    def test_recorded_evaluator_request_budget(self):
        # Compress the published local workload into one minute. Estimate four
        # additional transport requests per turn, with no real provider traffic.
        evidence = Path(__file__).resolve().parents[2] / "docs/evaluation_8g_final.json"
        cases = json.loads(evidence.read_text(encoding="utf-8"))["cases"]
        self.assertEqual(len(cases), 40)
        for case in cases:
            owner = case["id"]
            scope = {"method": "POST", "client": ("shared", 8080), "path": "/api/eval/token"}
            self.limits.ingress(scope)
            scope["path"] = "/api/chat"
            for _ in range(case["verified_turns"]):
                self.limits.ingress(scope)
                self.limits.start_chat(scope, owner)
                self.limits.finish(scope)
            scope["path"] = "/mcp"
            for _ in range(case["tool_calls"] + 4 * case["verified_turns"]):
                self.limits.ingress(scope)
                self.limits.admit(("mcp", owner, 60, 60))

    def test_chat_owner_rate_and_release(self):
        for _ in range(10):
            scope = {}
            self.limits.start_chat(scope, 1)
            with self.assertRaises(HTTPException):
                self.limits.start_chat({}, 1)
            self.limits.finish(scope)
        with self.assertRaises(HTTPException):
            self.limits.start_chat({}, 1)
        self.limits.start_chat({}, 2)
        self.now = 60
        self.limits.start_chat({}, 1)

    def test_declared_oversize(self):
        for path in ["/mcp", "/api/chat", "/api/eval/token", "/api/auth/signup"]:
            result = self.http.post(path, content=b"x", headers={"Content-Length": str(MAX_BODY+1)})
            self.assertEqual(result.status_code, 413)

    def test_mcp_authenticated_token_windows(self):
        from types import SimpleNamespace
        from starlette.responses import JSONResponse

        state = self.app.state
        state.mcp_security = SimpleNamespace(allowed_hosts=["testserver"], allowed_origins=[])
        state.mcp_manager = SimpleNamespace(handle_request=JSONResponse({}))
        with patch("backend.app.mcp_http.services", return_value=(None, None)), patch(
                "backend.app.mcp_http.transaction", return_value=nullcontext()), patch(
                "backend.app.mcp_http.identity", return_value=(1, "first")) as auth:
            for _ in range(60):
                self.assertEqual(self.http.post("/mcp").status_code, 200)
            blocked = self.http.post("/mcp")
            self.assertEqual(blocked.status_code, 429)
            self.assertEqual(blocked.headers["retry-after"], "60")
            auth.return_value = (1, "second")
            self.assertEqual(self.http.post("/mcp").status_code, 200)
            auth.return_value = (1, "first")
            self.now = 60
            self.assertEqual(self.http.post("/mcp").status_code, 200)


class RenderSettingsTests(TestCase):
    def test_runtime_only(self):
        env = {"DATABASE_URL": "postgresql://twiggy_runtime@fixture.neon.tech/example",
               "APP_MIGRATION_IDENTITY": "fixture/tenant/example"}
        with TemporaryDirectory() as tmp, patch("deploy.render_app.ROOT", Path(tmp)), patch.dict(
                os.environ, env, clear=True):
            self.assertEqual(runtime_settings()[1], ("fixture", "tenant", "example"))
            for name in ("TEST_DATABASE_URL", "test_database_url", "TEST_MIGRATION_IDENTITY", "PRODUCTION_DATABASE_URL",
                         "PRODUCTION_ROLE", "GOOGLE_API_KEY"):
                with patch.dict(os.environ, {name: "unused"}), self.assertRaises(RuntimeError):
                    runtime_settings()
            with patch.dict(os.environ, DATABASE_URL="postgresql://owner@fixture.neon.tech/example"):
                with self.assertRaises(RuntimeError):
                    runtime_settings()
            Path(tmp, ".env").touch()
            with self.assertRaises(RuntimeError):
                runtime_settings()


class ChunkTests(IsolatedAsyncioTestCase):
    async def test_failed_turn_releases_slot(self):
        limits = Limits()

        async def fail(scope, receive, send):
            limits.start_chat(scope, 42)
            raise RuntimeError("interrupted")

        async def receive():
            return {"type": "http.request"}

        scope = {"type": "http", "path": "/api/chat", "method": "POST", "headers": []}
        with self.assertRaisesRegex(RuntimeError, "interrupted"):
            await RequestGuard(fail, limits)(scope, receive, None)
        limits.start_chat({}, 42)

    async def test_chunked_and_misdeclared_bodies(self):
        for extra in (0, 1):
            for headers in ([], [(b"transfer-encoding", b"chunked")], [(b"content-length", b"1")]):
                events = iter([{"type": "http.request", "body": b"x"*MAX_BODY, "more_body": True},
                               {"type": "http.request", "body": b"y"*extra},
                               {"type": "http.disconnect"}])
                sent = []

                async def receive():
                    return next(events)

                async def send(message):
                    sent.append(message)

                async def downstream(scope, receive, send):
                    self.assertEqual(extra, 0)
                    self.assertEqual(len((await receive())["body"]), MAX_BODY)
                    self.assertEqual((await receive())["type"], "http.disconnect")
                    await Response(status_code=204)(scope, receive, send)

                scope = {"type": "http", "path": "/mcp", "method": "POST", "headers": headers}
                await RequestGuard(downstream, Limits())(scope, receive, send)
                self.assertEqual(sent[0]["status"], 413 if extra else 204)
