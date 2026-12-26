"""Order inputs accept no prices, addresses or ownership claims."""
from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

from .account_schemas import Input, ProfileView
from .cart_schemas import CartView


class PlaceOrder(Input):
    confirmation_id: str = Field(pattern=r"^[0-9a-f]{64}$", repr=False)
    approve_high_value: bool = False


class Challenge(BaseModel):
    stage: Literal["CONFIRM", "EXTRA_APPROVAL_REQUIRED"]
    confirmation_id: str = Field(repr=False)
    expires_at: datetime
    cart: CartView
    profile: ProfileView


class OrderLine(BaseModel):
    dish_id: str
    name: str
    quantity: int
    unit_price: int
    total: int


Status = Literal["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED", "CANCELLED"]


class OrderView(BaseModel):
    order_id: UUID
    restaurant_id: str
    items: list[OrderLine]
    total: int
    eta_minutes: int
    placed_at: datetime
    cancelled_at: datetime | None
    status: Status
    simulated: Literal[True] = True
