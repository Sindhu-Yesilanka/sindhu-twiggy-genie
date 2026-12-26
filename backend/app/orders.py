"""Simulated order history and cancellation. All queries are owner scoped."""
from datetime import datetime, timedelta
from uuid import UUID

import sqlalchemy as sa
from sqlalchemy.orm import Session, selectinload

from .models import Order
from .order_schemas import OrderLine, OrderView, Status


class OrderError(Exception):
    pass


def database_time(session: Session) -> datetime:
    return session.scalar(sa.select(sa.func.statement_timestamp()))


def status_at(order: Order, now: datetime) -> Status:
    if order.cancelled_at is not None:
        return "CANCELLED"
    elapsed = now - order.placed_at
    duration = timedelta(minutes=max(1, order.eta_minutes))
    if elapsed < duration / 10:
        return "PLACED"
    if elapsed < duration / 4:
        return "ACCEPTED"
    if elapsed < duration * 3 / 4:
        return "PREPARING"
    if elapsed < duration:
        return "OUT_FOR_DELIVERY"
    return "DELIVERED"


def describe(order: Order, now: datetime) -> OrderView:
    return OrderView(
        order_id=order.id, restaurant_id=order.restaurant_id, total=order.total,
        placed_at=order.placed_at, cancelled_at=order.cancelled_at, eta_minutes=order.eta_minutes,
        status=status_at(order, now),
        items=[OrderLine(dish_id=i.dish_id, name=i.name, quantity=i.quantity,
                         unit_price=i.unit_price, total=i.quantity * i.unit_price) for i in order.items],
    )


class OrderService:
    def __init__(self, session: Session, owner: UUID, clock=database_time):
        self.session = session
        self.clock = clock
        self.query = sa.select(Order).where(Order.user_id == owner).options(selectinload(Order.items))

    def _get(self, order_id, lock=False):
        query = self.query.where(Order.id == order_id)
        if lock:
            query = query.with_for_update().execution_options(populate_existing=True)
        order = self.session.scalar(query)
        if order is None:
            raise OrderError("order_not_found")
        return order

    def track(self, order_id: UUID) -> OrderView:
        order = self._get(order_id)
        return describe(order, self.clock(self.session))

    def by_cart_version(self, version: int) -> OrderView:
        order = self.session.scalar(self.query.where(Order.cart_version == version))
        if order is None:
            raise OrderError("order_not_found")
        return describe(order, self.clock(self.session))

    def history(self, limit=50, offset=0) -> list[OrderView]:
        query = self.query.order_by(Order.placed_at.desc(), Order.id.desc()).limit(limit).offset(offset)
        orders = self.session.scalars(query).all()
        now = self.clock(self.session)
        return [describe(order, now) for order in orders]

    def cancel(self, order_id: UUID) -> OrderView:
        order = self._get(order_id, lock=True)
        now = self.clock(self.session)
        if status_at(order, now) not in {"PLACED", "ACCEPTED"}:
            raise OrderError("cancellation_closed")
        order.cancelled_at = now
        self.session.flush()
        return describe(order, now)
