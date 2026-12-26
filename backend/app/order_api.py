"""Authenticated, simulated commerce only."""
from contextlib import contextmanager
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Request

from .accounts import AccountRoute, identity, services
from .cart_api import owned_cart
from .checkout import CheckoutService
from .database import transaction
from .order_schemas import Challenge, OrderView, PlaceOrder
from .orders import OrderError, OrderService

router = APIRouter(prefix="/api/orders", route_class=AccountRoute)


@contextmanager
def checkout(request):
    state = request.app.state
    try:
        with owned_cart(request) as cart:
            yield CheckoutService(cart, state.auth.settings.confirmation_ttl_seconds, state.order_clock)
    except OrderError as exc:
        raise HTTPException(409, str(exc)) from None


@contextmanager
def orders(request):
    engine, _ = services(request)
    try:
        with transaction(engine) as session:
            owner, _ = identity(request, session)
            yield OrderService(session, owner, request.app.state.order_clock)
    except OrderError as exc:
        raise HTTPException(404 if str(exc) == "order_not_found" else 409, str(exc)) from None


@router.post("/preview")
def preview(request: Request) -> Challenge:
    with checkout(request) as service:
        return service.preview()


@router.post("/place")
def place(request: Request, body: PlaceOrder) -> OrderView | Challenge:
    with checkout(request) as service:
        return service.place(body)


@router.get("")
def history(request: Request, limit: int = Query(50, ge=1, le=100),
            offset: int = Query(0, ge=0, le=2147483647)) -> list[OrderView]:
    with orders(request) as service:
        return service.history(limit, offset)


@router.get("/{order_id}")
def track(request: Request, order_id: UUID) -> OrderView:
    with orders(request) as service:
        return service.track(order_id)


@router.post("/{order_id}/cancel")
def cancel(request: Request, order_id: UUID) -> OrderView:
    with orders(request) as service:
        return service.cancel(order_id)
