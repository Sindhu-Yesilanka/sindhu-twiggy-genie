"""Short transactions claim a conversation turn without holding locks during network calls."""
import base64
from dataclasses import dataclass
from datetime import timedelta
import hashlib
import json
from uuid import UUID, uuid4

from cryptography.fernet import Fernet, InvalidToken
from fastapi import HTTPException
import sqlalchemy as sa

from .accounts import identity, services
from .commerce import CartError, CartService
from .database import transaction
from .models import Conversation, UserProfile


def cipher(token):
    # Domain separation from the bearer digest stored in auth_tokens.
    key = hashlib.sha256(b"genie-pending-v1\0" + token.encode()).digest()
    return Fernet(base64.urlsafe_b64encode(key))


@dataclass(repr=False)
class Turn:
    id: UUID
    owner: UUID
    lease: UUID
    token: str
    context: dict
    pending: dict | None
    totals: dict
    city: str | None = None


def claim(request, conversation_id):
    engine, _ = services(request)
    with transaction(engine) as session:
        owner, token = identity(request, session)
        request.app.state.limits.start_chat(request.scope, owner)
        if conversation_id:
            row = session.scalar(sa.select(Conversation).filter_by(
                id=conversation_id, user_id=owner).with_for_update())
            if row is None:
                raise HTTPException(404, "Conversation not found")
        else:
            row = Conversation(user_id=owner)
            session.add(row)
            session.flush()
        now = session.scalar(sa.select(sa.func.statement_timestamp()))
        if row.lease_until and row.lease_until > now:
            raise HTTPException(409, "Conversation busy")
        pending = None
        if row.pending:
            try:
                pending = json.loads(cipher(token).decrypt(row.pending))
            except InvalidToken:
                pass  # A different login must start a fresh preview.
        row.pending = None  # A crash or interrupted turn cannot resurrect an approval.
        row.lease = uuid4()
        row.lease_until = now + timedelta(seconds=150)
        return Turn(row.id, owner, row.lease, token, row.context, pending, row.metrics,
                    session.get(UserProfile, owner).city)


def update_budget(state, turn, expected, value):
    """Commit the locked cart and conversation together, even if streaming is interrupted."""
    with transaction(state.engine) as session:
        if state.auth.authenticate(session, turn.token) != turn.owner:
            raise HTTPException(401, "Invalid session")
        cart = CartService(session, state.catalog, turn.owner)
        row = session.scalar(sa.select(Conversation).filter_by(
            id=turn.id, user_id=turn.owner, lease=turn.lease).with_for_update())
        if row is None:
            raise CartError("stale_version")
        view = cart.set_order_budget(value, expected).model_dump(mode="json")
        row.context = {**turn.context, "cart": view,
                       "limits": {**turn.context["limits"], "max_total": value}}
    return view


def save(engine, turn, metrics):
    with transaction(engine) as session:
        row = session.scalar(sa.select(Conversation).filter_by(
            id=turn.id, user_id=turn.owner, lease=turn.lease).with_for_update())
        if row is None:
            raise RuntimeError("Turn no longer active")
        row.context = turn.context
        if turn.pending:
            row.pending = cipher(turn.token).encrypt(json.dumps(turn.pending).encode())
        row.lease = row.lease_until = None
        totals = dict(turn.totals)
        for key in ("turns", "tool_calls", "latency_ms", "model_calls", "usage_reports",
                    "input_tokens", "output_tokens", "thinking_tokens", "total_tokens"):
            totals[key] = totals.get(key, 0) + metrics[key]
        totals["cost_usd"] = None
        if metrics["estimated_usd"] is not None:
            totals["estimated_usd"] = round((totals.get("estimated_usd") or 0) + metrics["estimated_usd"], 9)
        row.metrics = totals
        return totals
