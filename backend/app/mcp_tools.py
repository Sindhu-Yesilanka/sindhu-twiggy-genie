"""Typed adapters for the eight authenticated commerce tools."""
from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, model_validator

from .account_schemas import Allergens, City, Input, Preference
from .accounts import identity, services
from .cart_schemas import AddItem, CartView, ChangeQuantity, DishId, Quantity
from .catalog_queries import search_catalogue
from .checkout import CheckoutService
from .commerce import CartService, narrow_diet
from .database import transaction
from .order_schemas import Challenge, OrderView, PlaceOrder
from .orders import OrderService
from .schemas import MenuResponse, RestaurantSearchParams, RestaurantSearchResponse


class Search(RestaurantSearchParams):
    city: City | None = None
    diet: Preference | None = None
    allergens: Allergens = Field(default_factory=list)
    budget: int | None = Field(default=None, ge=0, description="Explicit rupee cap for this search, combined with max_total.")
    quantity: Quantity = 1


class Menu(Input):
    max_eta: int | None = Field(default=None, ge=0)
    restaurant_id: str = Field(pattern=r"^R[0-9]{3}$")
    requested_diet: Preference | None = None
    extra_allergens: Allergens = Field(default_factory=list)
    max_total: int | None = Field(default=None, ge=0)


class DeliveryMenu(MenuResponse):
    eta_by_dish: dict[str, int]
    eta_source: str


class Mutation(ChangeQuantity):
    action: Literal["add", "set", "remove", "replace"] = "add"
    dish_id: DishId
    quantity: Quantity = 1
    replace_dish_id: DishId | None = None

    @model_validator(mode="after")
    def check_action(self):
        if (self.action == "replace") != (self.replace_dish_id is not None):
            raise ValueError("Supply replace_dish_id only for a replacement")
        if self.action == "set" and "quantity" not in self.model_fields_set:
            raise ValueError("An absolute quantity is required")
        if self.action == "remove" and self.model_fields_set - {"action", "dish_id", "expected_version"}:
            raise ValueError("Removal takes only the dish and optional version")
        return self


ORDER_ID = r"^[a-fA-F0-9]{8}-(?:[a-fA-F0-9]{4}-){3}[a-fA-F0-9]{12}$"


class OrderRef(Input):
    order_id: str = Field(pattern=ORDER_ID)


class TrackingRef(Input):
    order_id: str | None = Field(default=None, pattern=ORDER_ID)
    cart_version: int | None = Field(default=None, gt=0, le=9223372036854775807,
                                     description="Approved cart version for interrupted placement recovery only.")

    @model_validator(mode="after")
    def one_reference(self):
        if (self.order_id is None) == (self.cart_version is None):
            raise ValueError("Supply exactly one order reference")
        return self


class Approval(BaseModel):
    stage: Literal["CONFIRM", "EXTRA_APPROVAL_REQUIRED"]
    confirmation_id: str = Field(repr=False)
    expires_at: datetime
    cart: CartView

    @classmethod
    def public(cls, challenge: Challenge):
        return cls.model_validate(challenge.model_dump(exclude={"profile"}))


class Failure(BaseModel):
    error: str
    message: str
    conflicts: list[str] = Field(default_factory=list)


# name -> input, output, description, read-only
TOOLS = {
    "search_restaurants": (Search, RestaurantSearchResponse,
        "Search open restaurants in the saved city. Return the best safe matching dish per restaurant.", True),
    "get_menu": (Menu, DeliveryMenu,
        "List eligible dishes at one restaurant. Closed or out-of-city menus have no recommendations.", True),
    "add_to_cart": (Mutation, CartView,
        "Add a dish, set its absolute quantity, remove it, or replace a whole line at the same restaurant.", False),
    "view_cart": (Input, CartView, "Reprice the current cart and flag conflicts with current preferences.", True),
    "preview_order": (Input, Approval,
        "Preview a simulated order. Show the cart and wait for explicit approval before calling place_order.", False),
    "place_order": (PlaceOrder, OrderView | Approval,
        "Submit an approved preview once. EXTRA_APPROVAL_REQUIRED is not an order. Ask again and use the new ID.", False),
    "track_order": (TrackingRef, OrderView, "Track an owned order by order_id or recover by approved cart_version.", True),
    "cancel_order": (OrderRef, OrderView, "Cancel an owned simulated order before preparation starts.", False),
}


def browse(cart: CartService, args: Search | Menu):
    stored, active, catalog = cart.profile, cart.cart, cart.catalog
    limits = [n for n in (active.max_total, args.max_total) if n is not None]
    if isinstance(args, Search) and args.budget is not None:
        limits.append(args.budget)
    cap = min(limits, default=None)
    eta = min((n for n in (active.max_eta, args.max_eta) if n is not None), default=None)
    diet = narrow_diet(active.requested_diet, args.requested_diet)
    if isinstance(args, Search):
        if args.city is not None and catalog.city(args.city) != stored.city:
            raise ValueError("Outside saved city")
        params = args.model_copy(update={
            "lat": stored.location[0] if stored.location else None,
            "lng": stored.location[1] if stored.location else None,
            "city": stored.city, "diet": stored.diet,
            "requested_diet": narrow_diet(diet, args.diet),
            "allergens": sorted(stored.allergens.union(active.extra_allergens, args.allergens)),
            "budget": stored.budget, "max_total": cap, "max_eta": eta,
        })
        return search_catalogue(catalog, params)

    restaurant = catalog.restaurant(args.restaurant_id)
    blocked = set(active.extra_allergens).union(args.extra_allergens)
    dishes = [d for d in catalog.menu(args.restaurant_id)
              if not catalog.violations(stored, d["id"], blocked, diet)
              and (eta is None or catalog.eta_minutes(stored, d["id"]) <= eta)
              and (cap is None or d["price"] <= cap)]
    return DeliveryMenu(restaurant_id=args.restaurant_id, is_open=restaurant["is_open"],
                        count=len(dishes), dishes=dishes,
                        eta_source="delivery_pin" if stored.location else "city_estimate",
                        eta_by_dish={d["id"]: catalog.eta_minutes(stored, d["id"]) for d in dishes})


def mutate(cart: CartService, args: Mutation):
    if args.action == "remove":
        return cart.remove(args.dish_id, args.expected_version)
    item = AddItem.model_validate(args.model_dump(exclude={"action", "replace_dish_id"}))
    if args.action == "set":
        return cart.change(item.dish_id, item)
    if args.action == "replace":
        return cart.replace(args.replace_dish_id, item)
    return cart.add(item)


def execute(request, name, arguments):
    """Called in a worker. Verify the header again within the tool transaction."""
    engine, auth = services(request)
    state = request.app.state
    with transaction(engine) as session:
        owner, _ = identity(request, session)
        if name not in TOOLS:
            return Failure(error="unknown_tool", message="Select a listed tool.")
        args = TOOLS[name][0].model_validate(arguments, strict=True)
        if isinstance(args, (OrderRef, TrackingRef)):
            orders = OrderService(session, owner, state.order_clock)
            if isinstance(args, TrackingRef) and args.cart_version is not None:
                return orders.by_cart_version(args.cart_version)
            operation = orders.track if name == "track_order" else orders.cancel
            return operation(UUID(args.order_id))

        cart = CartService(session, state.catalog, owner)
        if isinstance(args, (Search, Menu)):
            return browse(cart, args)
        if name == "view_cart":
            return cart.view()
        if name == "add_to_cart":
            return mutate(cart, args)
        checkout = CheckoutService(cart, auth.settings.confirmation_ttl_seconds, state.order_clock)
        result = checkout.preview() if name == "preview_order" else checkout.place(args)
        return Approval.public(result) if isinstance(result, Challenge) else result
