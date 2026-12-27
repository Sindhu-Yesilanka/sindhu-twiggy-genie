"""Authenticated POST event stream. No client-supplied roles or transcripts."""
import asyncio
import json
from datetime import timedelta
from time import perf_counter

from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse
import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from starlette.concurrency import run_in_threadpool

from .accounts import AccountRoute
from .chat_state import claim, save, update_budget
from .genie import Agent
from .genie_model import Gemini, GenieSettings
from .genie_policy import Clarify, Message

router = APIRouter(route_class=AccountRoute)


async def stream(state, turn, body):
    queue = asyncio.Queue()
    started = perf_counter()
    metrics = dict(turns=1, tool_calls=0, latency_ms=0, model_calls=0, usage_reports=0,
                   input_tokens=0, output_tokens=0, thinking_tokens=0, total_tokens=0,
                   estimated_usd=None, cost_usd=None)

    def emit(event, data):
        queue.put_nowait((event, data))

    async def work():
        try:
            settings = state.genie_settings
            async with asyncio.timeout(110):
                async with httpx.AsyncClient(headers={"Authorization": "Bearer " + turn.token},
                                             trust_env=False, follow_redirects=False, timeout=30) as http:
                    async with streamable_http_client(settings.genie_mcp_url, http_client=http) as streams:
                        async with ClientSession(*streams[:2], read_timeout_seconds=timedelta(seconds=30)) as client:
                            await client.initialize()
                            async def set_budget(expected, value):
                                return await run_in_threadpool(update_budget, state, turn, expected, value)

                            agent = Agent(turn, client, settings, state.genie_model, emit, metrics,
                                          state.catalog, set_budget=set_budget)
                            try:
                                await agent.run(body)
                            except Clarify as exc:
                                agent.say(str(exc))
                            except ValueError:
                                agent.say("Which supported dish or restriction should I use?")
        except Exception:
            turn.pending = None
            code = ("write_uncertain" if turn.context.get("unresolved_write") else
                    "provider_unavailable" if metrics.get("phase") == "provider" else "transport_interrupted")
            metrics["failure"] = code
            emit("error", {"code": code,
                           "message": "Check your cart and order history before retrying."})
        finally:
            metrics["latency_ms"] = round((perf_counter() - started) * 1000)
            try:
                totals = await run_in_threadpool(save, state.engine, turn, metrics)
                emit("metrics", {"turn": metrics, "conversation": totals})
            except Exception:
                emit("error", {"code": "state_unavailable"})
            queue.put_nowait(None)

    emit("conversation", {"conversation_id": str(turn.id)})
    task = asyncio.create_task(work())
    try:
        while True:
            item = await queue.get()
            if item is None:
                break
            name, data = item
            yield f"event: {name}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"
        yield "event: done\ndata: {}\n\n"
    finally:
        if not task.done():
            task.cancel()
        await asyncio.gather(task, return_exceptions=True)


@router.post("/api/chat")
async def chat(request: Request, body: Message):
    turn = await run_in_threadpool(claim, request, body.conversation_id)
    return StreamingResponse(stream(request.app.state, turn, body), media_type="text/event-stream",
                             headers={"X-Accel-Buffering": "no"})


def install_chat(app):
    app.state.genie_settings = GenieSettings()
    app.state.genie_model = Gemini
    app.include_router(router)
