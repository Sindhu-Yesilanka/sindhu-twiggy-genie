"""Persistent identity records. The official catalogue remains read-only in memory."""
from datetime import datetime
from uuid import UUID, uuid4

import sqlalchemy as sa
from sqlalchemy.ext.mutable import MutableList
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class Conversation(Base):
    __tablename__ = "conversations"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(sa.ForeignKey("users.id", ondelete="CASCADE"), index=True)
    context: Mapped[dict] = mapped_column(sa.JSON, default=dict)
    pending: Mapped[bytes | None]
    metrics: Mapped[dict] = mapped_column(sa.JSON, default=dict)
    lease: Mapped[UUID | None]
    lease_until: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))


class Cart(Base):
    __tablename__ = "carts"
    __table_args__ = (
        sa.UniqueConstraint("user_id", "restaurant_id"),
        sa.CheckConstraint("version >= 0", name="ck_cart_version"),
        sa.CheckConstraint("max_total >= 0", name="ck_cart_limit"),
        sa.CheckConstraint("max_eta >= 0", name="ck_cart_eta"),
        sa.CheckConstraint("requested_diet IN ('veg','jain','eggetarian','nonveg')", name="ck_cart_diet"),
    )

    user_id: Mapped[UUID] = mapped_column(sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    restaurant_id: Mapped[str | None] = mapped_column(sa.String(4))
    version: Mapped[int] = mapped_column(sa.BigInteger, server_default=sa.text("0"))
    max_total: Mapped[int | None] = mapped_column(sa.BigInteger)
    max_eta: Mapped[int | None]
    requested_diet: Mapped[str | None] = mapped_column(sa.String(16))
    extra_allergens: Mapped[list[str]] = mapped_column(sa.ARRAY(sa.Text), server_default=sa.text("'{}'::text[]"))


class CartItem(Base):
    __tablename__ = "cart_items"
    __table_args__ = (
        sa.ForeignKeyConstraint(["user_id", "restaurant_id"], ["carts.user_id", "carts.restaurant_id"],
                                ondelete="CASCADE"),
        sa.CheckConstraint("quantity > 0", name="ck_cart_quantity"),
    )

    user_id: Mapped[UUID] = mapped_column(primary_key=True)
    dish_id: Mapped[str] = mapped_column(sa.String(5), primary_key=True)
    restaurant_id: Mapped[str] = mapped_column(sa.String(4))
    quantity: Mapped[int]


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        sa.CheckConstraint(
            "(account_type = 'regular' AND email IS NOT NULL AND btrim(email) <> '' "
            "AND email = lower(btrim(email)) AND password_hash IS NOT NULL "
            "AND btrim(password_hash) <> '') OR "
            "(account_type = 'eval' AND email IS NULL AND password_hash IS NULL)",
            name="ck_users_credentials",
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    account_type: Mapped[str] = mapped_column(sa.String(16))
    email: Mapped[str | None] = mapped_column(sa.String(320), unique=True)
    password_hash: Mapped[str | None] = mapped_column(sa.Text)
    created_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), server_default=sa.func.now())

    profile: Mapped["UserProfile | None"] = relationship(
        back_populates="user", cascade="all, delete-orphan", passive_deletes=True
    )
    tokens: Mapped[list["AuthToken"]] = relationship(
        back_populates="user", cascade="all, delete-orphan", passive_deletes=True
    )


class UserProfile(Base):
    __tablename__ = "profiles"
    __table_args__ = (
        sa.CheckConstraint("diet IN ('veg','jain','eggetarian','nonveg')", name="ck_profiles_diet"),
        sa.CheckConstraint("btrim(city) <> '' AND city = btrim(city)", name="ck_profiles_city"),
        sa.CheckConstraint("address IS NULL OR btrim(address) <> ''", name="ck_profiles_address"),
        sa.CheckConstraint("budget >= 0", name="ck_profiles_budget"),
        sa.CheckConstraint(
            "coalesce(array_ndims(allergens), 1) = 1 AND "
            "allergens <@ ARRAY['dairy','gluten','soy','peanut','tree_nut','egg','shellfish']::text[]",
            name="ck_profiles_allergens",
        ),
    )

    user_id: Mapped[UUID] = mapped_column(sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    city: Mapped[str] = mapped_column(sa.String(64))
    address: Mapped[str | None] = mapped_column(sa.Text)
    diet: Mapped[str] = mapped_column(sa.String(16))
    allergens: Mapped[list[str]] = mapped_column(
        MutableList.as_mutable(sa.ARRAY(sa.Text)), server_default=sa.text("'{}'::text[]")
    )
    budget: Mapped[int] = mapped_column(server_default=sa.text("500"))
    updated_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), server_default=sa.func.now(), onupdate=sa.func.now()
    )
    user: Mapped[User] = relationship(back_populates="profile")


class AuthToken(Base):
    __tablename__ = "auth_tokens"
    __table_args__ = (
        sa.CheckConstraint("octet_length(token_hash) = 32", name="ck_tokens_digest"),
        sa.CheckConstraint("expires_at > created_at", name="ck_tokens_expiry"),
        sa.CheckConstraint("revoked_at IS NULL OR revoked_at >= created_at", name="ck_tokens_revocation"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(sa.ForeignKey("users.id", ondelete="CASCADE"), index=True)
    token_hash: Mapped[bytes] = mapped_column(sa.LargeBinary, unique=True)
    created_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), server_default=sa.func.now())
    expires_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    user: Mapped[User] = relationship(back_populates="tokens")


class Confirmation(Base):
    __tablename__ = "confirmations"
    __table_args__ = (
        sa.CheckConstraint("octet_length(digest) = 32 AND octet_length(binding) = 32", name="ck_confirmation_hash"),
        sa.CheckConstraint("expires_at > issued_at", name="ck_confirmation_expiry"),
        sa.CheckConstraint("consumed_at IS NULL OR (consumed_at >= issued_at AND consumed_at < expires_at)",
                           name="ck_confirmation_use"),
    )

    digest: Mapped[bytes] = mapped_column(primary_key=True)
    user_id: Mapped[UUID] = mapped_column(sa.ForeignKey("users.id", ondelete="CASCADE"), index=True)
    binding: Mapped[bytes]
    extra_approval: Mapped[bool]
    issued_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True))
    consumed_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))


class Order(Base):
    __tablename__ = "orders"
    __table_args__ = (
        sa.UniqueConstraint("user_id", "cart_version"),
        sa.CheckConstraint("total >= 0 AND cart_version > 0 AND eta_minutes >= 0", name="ck_order_values"),
        sa.CheckConstraint("cancelled_at IS NULL OR cancelled_at >= placed_at", name="ck_order_cancel"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(sa.ForeignKey("users.id", ondelete="CASCADE"))
    cart_version: Mapped[int] = mapped_column(sa.BigInteger)
    restaurant_id: Mapped[str] = mapped_column(sa.String(4))
    profile_snapshot: Mapped[dict] = mapped_column(sa.JSON)
    total: Mapped[int] = mapped_column(sa.BigInteger)
    eta_minutes: Mapped[int]
    placed_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True))
    cancelled_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    items: Mapped[list["OrderItem"]] = relationship(order_by="OrderItem.dish_id", passive_deletes=True)


class OrderItem(Base):
    __tablename__ = "order_items"
    __table_args__ = (sa.CheckConstraint("quantity > 0 AND unit_price >= 0", name="ck_order_line"),)

    order_id: Mapped[UUID] = mapped_column(sa.ForeignKey("orders.id", ondelete="CASCADE"), primary_key=True)
    dish_id: Mapped[str] = mapped_column(sa.String(5), primary_key=True)
    name: Mapped[str]
    quantity: Mapped[int]
    unit_price: Mapped[int]
