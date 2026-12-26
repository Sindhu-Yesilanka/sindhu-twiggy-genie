"""One-use approvals for simulated orders. The caller commits before publishing results."""
import hashlib
import json
import secrets
from datetime import timedelta, timezone

import sqlalchemy as sa

from .account_schemas import ProfileView
from .commerce import CartService
from .models import Confirmation, Order, OrderItem
from .order_schemas import Challenge, OrderView, PlaceOrder
from .orders import OrderError, database_time, describe


def digest(value: str) -> bytes:
    return hashlib.sha256(value.encode("utf-8")).digest()


class CheckoutService:
    def __init__(self, cart: CartService, ttl_seconds: int, clock=database_time):
        self.cart = cart
        self.session = cart.session
        self.owner = cart.cart.user_id
        self.clock = clock
        self.ttl = timedelta(seconds=ttl_seconds)

    def _snapshot(self):
        view = self.cart.view()
        if view.blocked:
            raise OrderError("cart_blocked")
        prefs = self.cart.profile
        profile = ProfileView(city=prefs.city, address=self.cart.address, diet=prefs.diet,
                              allergens=sorted(prefs.allergens), budget=prefs.budget)
        data = {
            "profile": profile.model_dump(), "cart": view.model_dump(),
            "updated": self.cart.profile_updated_at.astimezone(timezone.utc).isoformat(),
        }
        binding = digest(json.dumps(data, sort_keys=True, separators=(",", ":")))
        return view, profile, binding

    def _challenge(self, snapshot, now, expires, extra):
        view, profile, binding = snapshot
        secret = secrets.token_hex(32)
        self.session.add(Confirmation(
            user_id=self.owner, digest=digest(secret), binding=binding, extra_approval=extra,
            issued_at=now, expires_at=expires,
        ))
        self.session.flush()
        return Challenge(stage="EXTRA_APPROVAL_REQUIRED" if extra else "CONFIRM",
                         confirmation_id=secret, expires_at=expires, cart=view, profile=profile)

    def preview(self) -> Challenge:
        snapshot = self._snapshot()
        now = self.clock(self.session)
        return self._challenge(snapshot, now, now + self.ttl, False)

    def place(self, body: PlaceOrder) -> OrderView | Challenge:
        # CartService already locked the current profile before reading the cart.
        approval = self.session.scalar(sa.select(Confirmation).where(
            Confirmation.user_id == self.owner,
            Confirmation.digest == digest(body.confirmation_id),
            Confirmation.consumed_at.is_(None),
        ).with_for_update())
        if approval is None or body.approve_high_value != approval.extra_approval:
            raise OrderError("invalid_confirmation")

        snapshot = self._snapshot()
        view, profile, binding = snapshot
        now = self.clock(self.session)
        if not approval.issued_at <= now < approval.expires_at:
            raise OrderError("expired_confirmation")
        if approval.binding != binding:
            raise OrderError("stale_confirmation")

        approval.consumed_at = now
        if view.requires_extra_confirmation and not approval.extra_approval:
            # Rotate the secret without extending the original approval window.
            return self._challenge(snapshot, now, approval.expires_at, True)

        order = Order(
            user_id=self.owner, cart_version=view.version, restaurant_id=view.restaurant_id,
            profile_snapshot=profile.model_dump(), placed_at=now, total=view.total,
            eta_minutes=view.eta_minutes,
            items=[OrderItem(dish_id=line.dish_id, name=line.name, quantity=line.quantity,
                             unit_price=line.unit_price) for line in view.items],
        )
        self.session.add(order)
        self.session.flush()
        self.cart.clear_after_placement()
        return describe(order, now)
