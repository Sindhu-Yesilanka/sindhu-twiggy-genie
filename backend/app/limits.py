"""Single-worker admission control. Never use user-supplied proxy headers as identity."""
from collections import deque
from math import ceil
from threading import Lock
from time import monotonic

from fastapi import HTTPException
from starlette.responses import JSONResponse

MAX_BODY = 1 << 20
# Per socket peer and process, respectively. All windows slide.
PUBLIC = {
    "/api/eval/token": (40, 80),
    "/api/auth/signup": (5, 20),
    "/api/auth/login": (10, 60),
}


def limited(seconds):
    return HTTPException(429, "Too many requests", headers={
        "Retry-After": str(max(1, ceil(seconds))), "Cache-Control": "no-store"})


class Limits:
    def __init__(self, clock=monotonic):
        self.clock = clock
        self.lock = Lock()
        self.windows = {}
        self.active = set()

    def admit(self, *rules, chat=None):
        # Includes calls from the authentication thread pool. Charge all rules or none.
        with self.lock:
            now = self.clock()
            if chat is not None and (chat in self.active or len(self.active) >= 24):
                raise limited(2)
            if len(self.windows) >= 2048:
                self.windows = {k: q for k, q in self.windows.items() if q and q[-1] + k[2] > now}
            pending = []
            wait = 0
            for name, subject, seconds, maximum in rules:
                key = (name, subject, seconds)
                events = self.windows.get(key, deque())
                while events and events[0] + seconds <= now:
                    events.popleft()
                if len(events) >= maximum:
                    wait = max(wait, events[0] + seconds - now)
                pending.append((key, events))
            if wait:
                raise limited(wait)
            if len(self.windows) + sum(key not in self.windows for key, _ in pending) > 2048:
                raise limited(60)
            for key, events in pending:
                events.append(now)
                self.windows[key] = events
            if chat is not None:
                self.active.add(chat)

    def start_chat(self, scope, owner):
        self.admit(("turn", owner, 60, 10), chat=owner)
        scope["twiggy.chat_owner"] = owner

    def finish(self, scope):
        with self.lock:
            self.active.discard(scope.pop("twiggy.chat_owner", None))

    def ingress(self, scope):
        path = scope["path"]
        peer = (scope.get("client") or ("unknown",))[0]
        if path in PUBLIC and scope["method"] == "POST":
            client, total = PUBLIC[path]
            rules = [(path, peer, 60, client), (path, None, 60, total)]
            if path == "/api/eval/token":
                rules.extend([(path, peer, 600, 60), (path, None, 600, 120)])
            self.admit(*rules)
        elif path == "/mcp":
            self.admit((path, None, 60, 600))
        elif path == "/api/chat":
            self.admit((path, None, 60, 60))


class RequestGuard:
    def __init__(self, app, limits):
        self.app = app
        self.limits = limits

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        try:
            self.limits.ingress(scope)
        except HTTPException as exc:
            return await JSONResponse({"detail": exc.detail}, exc.status_code,
                                      headers=exc.headers)(scope, receive, send)

        # Validate before invoking any route, even one that never consumes its body.
        too_large = JSONResponse({"detail": "Request body too large"}, 413)
        for name, value in scope["headers"]:
            if name == b"content-length":
                size = value.strip().lstrip(b"0") or b"0"
                if not size.isdigit() or len(size) > 7 or int(size) > MAX_BODY:
                    return await too_large(scope, receive, send)
        body = bytearray()
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            chunk = message.get("body", b"")
            if len(body) + len(chunk) > MAX_BODY:
                return await too_large(scope, receive, send)
            body.extend(chunk)
            if not message.get("more_body"):
                break

        async def replay():
            nonlocal body
            if body is None:
                return await receive()  # keep SSE and MCP disconnect notifications live
            data, body = bytes(body), None
            return {"type": "http.request", "body": data, "more_body": False}

        try:
            await self.app(scope, replay, send)
        finally:
            self.limits.finish(scope)
