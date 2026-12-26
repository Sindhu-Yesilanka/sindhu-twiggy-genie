"""Bearer-only carts with no client-supplied ownership fields."""
from contextlib import contextmanager
from uuid import UUID

import sqlalchemy as sa
from fastapi import APIRouter, HTTPException, Query, Request

from .accounts import AccountRoute, identity, services
from .cart_schemas import AddItem, CartView, ChangeQuantity, DishId
from .commerce import CartError, CartService, narrow_diet
from .database import transaction
from .models import Conversation
from .mcp_tools import Menu, Search, browse
from .schemas import RestaurantSearchResponse

router = APIRouter(prefix="/api/cart", route_class=AccountRoute)


@contextmanager
def owned_cart(request):
    engine, _ = services(request)
    try:
        with transaction(engine) as session:
            owner, _ = identity(request, session)
            yield CartService(session, request.app.state.catalog, owner)
    except CartError as exc:
        code = 404 if exc.reasons[0] in {"unknown_dish", "item_not_found", "missing_profile"} else 409
        raise HTTPException(code, {"conflicts": exc.reasons}) from None


@router.get("")
def view(request: Request) -> CartView:
    with owned_cart(request) as cart:
        return cart.view()


@router.get("/suggestions")
def suggestions(request: Request) -> RestaurantSearchResponse:
    # Keep the saved delivery pin out of browser URLs and access logs.
    with owned_cart(request) as cart:
        return browse(cart, Search(limit=4))


def apply_context(cart, body, conversation_id):
    if conversation_id:
        # UI steppers can follow a search that tightened limits after the last add.
        row = cart.session.scalar(sa.select(Conversation).filter_by(
            id=conversation_id, user_id=cart.cart.user_id).with_for_update())
        if row is None:
            raise HTTPException(404, "Conversation not found")
        limits = row.context.get("limits", {})
        for key in ("max_total", "max_eta"):
            if key in limits:
                value = getattr(body, key)
                setattr(body, key, limits[key] if value is None else min(value, limits[key]))
        body.extra_allergens = sorted(set(body.extra_allergens).union(limits.get("extra_allergens", [])))
        body.requested_diet = narrow_diet(body.requested_diet, limits.get("requested_diet"))


@router.get("/discover")
def discover(request: Request, conversation_id: UUID | None = None,
             restaurant_id: str | None = Query(None, pattern=r"^R[0-9]{3}$")):
    with owned_cart(request) as cart:
        query = ChangeQuantity(quantity=1)
        apply_context(cart, query, conversation_id)
        filters = query.model_dump(exclude={"quantity", "expected_version"})
        if restaurant_id:
            try:
                restaurant = cart.catalog.restaurant(restaurant_id)
            except ValueError:
                raise HTTPException(404, "Unknown restaurant") from None
            if restaurant["city"] != cart.profile.city:
                raise HTTPException(404, "Outside delivery area")
            result = browse(cart, Menu(restaurant_id=restaurant_id, **filters)).model_dump()
            result["restaurant"] = restaurant
        else:
            search = Search(limit=100, allergens=filters.pop("extra_allergens"), **filters)
            result = browse(cart, search).model_dump()
        return dict(result, filters=query.model_dump(exclude={"quantity", "expected_version"}))


@router.get("/facts")
def facts(request: Request):
    with owned_cart(request) as cart:
        return {line.dish_id: cart.catalog.dish(line.dish_id)
                for line in cart.view().items if line.name is not None}


@router.post("/items")
def add(request: Request, body: AddItem, conversation_id: UUID | None = None) -> CartView:
    with owned_cart(request) as cart:
        apply_context(cart, body, conversation_id)
        return cart.add(body)


@router.patch("/items/{dish_id}")
def change(request: Request, dish_id: DishId, body: ChangeQuantity, conversation_id: UUID | None = None) -> CartView:
    with owned_cart(request) as cart:
        apply_context(cart, body, conversation_id)
        return cart.change(dish_id, body)


@router.delete("/items/{dish_id}")
def remove(request: Request, dish_id: DishId, expected_version: int | None = Query(None, ge=0)) -> CartView:
    with owned_cart(request) as cart:
        return cart.remove(dish_id, expected_version)
