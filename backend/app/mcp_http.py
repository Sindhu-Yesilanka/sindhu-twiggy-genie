"""Stateless official SDK transport, mounted at one authenticated ASGI route."""
import json
import re
from contextlib import asynccontextmanager
from hashlib import sha256
from urllib.parse import urlsplit

from fastapi import HTTPException
from mcp import types
from mcp.server import Server
from mcp.server.streamable_http_manager import StreamableHTTPSessionManager
from mcp.server.transport_security import TransportSecuritySettings
from pydantic import TypeAdapter
from pydantic_settings import BaseSettings, SettingsConfigDict
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import MutableHeaders
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

from .accounts import identity, services
from .commerce import CartError
from .config import ROOT
from .database import transaction
from .location import LocationError
from .mcp_tools import TOOLS, Failure, execute
from .orders import OrderError


class MCPSettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT / ".env", extra="ignore", hide_input_in_errors=True)
    mcp_allowed_hosts: list[str] = ["127.0.0.1:*", "localhost:*"]
    mcp_allowed_origins: list[str] = []

    def security(self):
        for host in self.mcp_allowed_hosts:
            if host not in ("127.0.0.1:*", "localhost:*") and not re.fullmatch(
                    r"[a-zA-Z0-9.-]+(?::[0-9]{1,5})?", host):
                raise ValueError("Configure exact MCP host names")
        for origin in self.mcp_allowed_origins:
            target = urlsplit(origin)
            if (target.scheme != "https" or origin != "https://" + target.netloc
                    or not re.fullmatch(r"[a-zA-Z0-9.-]+(?::[0-9]{1,5})?", target.netloc)):
                raise ValueError("Configure exact HTTPS MCP origins")
        return TransportSecuritySettings(enable_dns_rebinding_protection=True,
            allowed_hosts=self.mcp_allowed_hosts, allowed_origins=self.mcp_allowed_origins)


HELP = {
    "city": "Optional alias of the saved delivery city. Other cities are rejected.",
    "diet": "Additional dietary restriction. Cannot override the saved diet.",
    "requested_diet": "Narrow the permitted dishes further.",
    "allergens": "Allergens to exclude in addition to saved restrictions.",
    "extra_allergens": "Additional allergens to exclude. Cart restrictions persist until empty.",
    "quantity": "Positive item count. Cart set requires this field and remove omits it.",
    "max_total": "Hard rupee cap for the matched quantity or the entire proposed cart.",
    "dish_id": "Original dataset dish ID. For replace, supply the new dish here.",
    "restaurant_id": "Original restaurant ID from the catalogue.",
    "action": "add increments, set assigns, remove deletes a line, replace swaps a line atomically.",
    "replace_dish_id": "Existing dish ID to remove on replace. Omit for other actions.",
    "expected_version": "Reject an edit if the current cart version differs.",
    "confirmation_id": "Single-use ID returned by the latest approved preview or extra challenge.",
    "approve_high_value": "True only after the user approves the separate high-value challenge.",
    "order_id": "UUID of an order placed by this authenticated user.",
    "max_eta": "Maximum delivery time in minutes.",
    "lat": "Omit. Authenticated searches use the saved delivery pin or city estimate.",
    "lng": "Omit. Authenticated searches use the saved delivery pin or city estimate.",
    "limit": "Maximum restaurants to return.",
    "min_spice": "Minimum spice level from zero to five.",
    "dish_category": "Filter by catalogue category without changing dietary permissions.",
    "dish_query": "Text to match in catalogue dish names.",
    "restaurant_query": "Text to match in restaurant names.",
    "cuisine": "Catalogue cuisine to match.",
    "version": "Cart revision to pass as expected_version on the next edit.",
    "total": "Item subtotal or combined total in whole rupees.",
    "eta_minutes": "Estimated preparation and travel time in minutes.",
    "unit_price": "Catalogue price per item in whole rupees.",
    "above_default_budget": "The saved budget is a preference, distinct from a hard spending limit.",
    "requires_extra_confirmation": "Above ₹2,000 the first approval must yield a new challenge.",
    "expires_at": "Exclusive deadline for the current confirmation, including both approval stages.",
    "status": "Current simulated lifecycle state. Cancellation closes at PREPARING.",
    "stage": "EXTRA_APPROVAL_REQUIRED means no order exists yet.",
    "blocked": "An empty cart or a cart with conflicts cannot proceed.",
    "error": "Stable failure code for the caller.",
    "conflicts": "Safety or cart conflicts that must be resolved.",
}


def schema(model):
    result = TypeAdapter(model).json_schema()
    result["type"] = "object"
    for definition in [result, *result.get("$defs", {}).values()]:
        for key, field in definition.get("properties", {}).items():
            field.setdefault("description", HELP.get(key, key.replace("_", " ").capitalize() + "."))
    return result


def tool_list():
    return [types.Tool(
        name=name, description=description, inputSchema=schema(inputs), outputSchema=schema(output | Failure),
        annotations=types.ToolAnnotations(readOnlyHint=read, destructiveHint=not read,
                                          idempotentHint=read, openWorldHint=False),
    ) for name, (inputs, output, description, read) in TOOLS.items()]


def invoke(request, name, arguments):
    try:
        result = execute(request, name, arguments)
    except CartError as exc:
        message = "Check the cart and restrictions."
        if "budget_exceeded" in exc.reasons and exc.proposal is not None:
            message = (f"₹{exc.proposal.total} > ₹{exc.proposal.max_total}. "
                       "Reduce the quantity or set a higher order budget.")
        result = Failure(error="cart_conflict", message=message, conflicts=exc.reasons)
    except OrderError as exc:
        result = Failure(error=str(exc), message="Check the order or request a fresh eligible preview.")
    except HTTPException as exc:
        result = (Failure(error="unauthorized", message="A valid session is required.") if exc.status_code == 401
                  else Failure(error="unavailable", message="Service unavailable."))
    except LocationError as exc:
        result = Failure(error="invalid_input", message=str(exc), conflicts=["outside_city"])
    except ValueError:
        result = Failure(error="invalid_input", message="Check the arguments, saved city and catalogue IDs.")
    except Exception:
        result = Failure(error="unavailable", message="Service unavailable. Check current state before retrying.")
    data = result.model_dump(mode="json")
    return types.CallToolResult(isError=isinstance(result, Failure), structuredContent=data,
        content=[types.TextContent(type="text", text=json.dumps(data, ensure_ascii=False, indent=2))])


def manager_for(security):
    server = Server("twiggy-genie")
    tools = tool_list()

    @server.list_tools()
    async def list_tools():
        return tools

    # Strict Pydantic validation inside execute avoids SDK errors echoing supplied values.
    @server.call_tool(validate_input=False)
    async def call_tool(name: str, arguments: dict):
        return await run_in_threadpool(invoke, server.request_context.request, name, arguments)

    return StreamableHTTPSessionManager(app=server, stateless=True, json_response=True,
                                        security_settings=security)


def authenticate(request):
    engine, _ = services(request)
    with transaction(engine) as session:
        _, token = identity(request, session)
        request.app.state.limits.admit(("mcp", sha256(token.encode()).digest(), 60, 60))


class ProtectedTransport:
    async def __call__(self, scope, receive, send):
        request = Request(scope)
        state = request.app.state
        hosts = request.headers.getlist("host")
        origins = request.headers.getlist("origin")
        allowed = state.mcp_security
        if len(hosts) != 1 or "*" in hosts[0] or not (
            hosts[0] in allowed.allowed_hosts or
            (re.fullmatch(r"(127\.0\.0\.1|localhost):[0-9]{1,5}", hosts[0])
             and hosts[0].split(":")[0] + ":*" in allowed.allowed_hosts)
        ):
            response = JSONResponse({"error": "invalid_host"}, 421)
        elif origins and (len(origins) != 1 or origins[0] not in allowed.allowed_origins):
            response = JSONResponse({"error": "invalid_origin"}, 403)
        else:
            try:
                await run_in_threadpool(authenticate, request)
            except HTTPException as exc:
                error = {401: "unauthorized", 429: "rate_limited"}.get(exc.status_code, "unavailable")
                response = JSONResponse({"error": error},
                                        exc.status_code, headers=exc.headers)
            except Exception:
                response = JSONResponse({"error": "unavailable"}, 503)
            else:
                async def no_store(message):
                    if message["type"] == "http.response.start":
                        MutableHeaders(scope=message)["Cache-Control"] = "no-store"
                    await send(message)

                return await state.mcp_manager.handle_request(scope, receive, no_store)
        response.headers["Cache-Control"] = "no-store"
        await response(scope, receive, send)


def install_mcp(app):
    rest_lifespan = app.router.lifespan_context

    @asynccontextmanager
    async def lifespan(app):
        async with rest_lifespan(app):
            app.state.mcp_security = MCPSettings().security()
            manager = manager_for(app.state.mcp_security)
            async with manager.run():
                app.state.mcp_manager = manager
                try:
                    yield
                finally:
                    del app.state.mcp_manager

    app.router.lifespan_context = lifespan
    app.router.routes.append(Route("/mcp", ProtectedTransport(), name="authenticated_mcp"))
