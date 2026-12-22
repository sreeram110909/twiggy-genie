"""Identity, catalogue and commerce. Money is integer paise, times are timezone-aware."""

from datetime import datetime
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    FetchedValue,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

DIETS = ("veg", "jain", "eggetarian", "nonveg")
ALLERGENS = ("peanut", "tree_nut", "dairy", "gluten", "soy", "egg", "shellfish")
CITIES = ("Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Chennai", "Pune")
CATEGORIES = ("veg", "egg", "nonveg")


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    account_type: Mapped[str]
    login_identifier: Mapped[str | None] = mapped_column(String(64), unique=True)
    password_hash: Mapped[str | None]
    diet: Mapped[str]
    allergens: Mapped[list[str]] = mapped_column(ARRAY(Text))
    budget_paise: Mapped[int] = mapped_column(BigInteger)
    profile_version: Mapped[int] = mapped_column(server_default="1")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    __table_args__ = (
        CheckConstraint(
            "(account_type='registered' AND login_identifier IS NOT NULL "
            "AND login_identifier=lower(login_identifier) AND password_hash IS NOT NULL) OR "
            "(account_type='evaluation' AND login_identifier IS NULL AND password_hash IS NULL)"
        ),
        CheckConstraint(f"diet IN {DIETS}"),
        CheckConstraint(f"allergens <@ ARRAY{list(ALLERGENS)}::text[]"),
        CheckConstraint("budget_paise >= 0 AND profile_version > 0"),
    )


class Address(Base):
    __tablename__ = "addresses"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), index=True)
    label: Mapped[str]
    address_text: Mapped[str | None]
    city: Mapped[str]
    latitude: Mapped[Decimal] = mapped_column(Numeric(10, 7))
    longitude: Mapped[Decimal] = mapped_column(Numeric(10, 7))
    coordinate_source: Mapped[str]
    is_default: Mapped[bool]
    __table_args__ = (
        Index(
            "one_default_address",
            "user_id",
            unique=True,
            postgresql_where=text("is_default"),
        ),
        CheckConstraint(f"city IN {CITIES}"),
        CheckConstraint(
            "latitude BETWEEN -90 AND 90 AND longitude BETWEEN -180 AND 180"
        ),
        CheckConstraint(
            "(coordinate_source='saved' AND address_text IS NOT NULL AND btrim(address_text)<>'') "
            "OR (coordinate_source='city_estimate' AND address_text IS NULL)"
        ),
    )


class AuthToken(Base):
    __tablename__ = "auth_tokens"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), index=True)
    token_digest: Mapped[str] = mapped_column(String(64), unique=True)
    scope: Mapped[str]
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # Omit the nullable grant from ordinary inserts and reads during staged rollout.
    __mapper_args__ = {"eager_defaults": False}
    demo_inference_until: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), deferred=True, server_default=FetchedValue()
    )
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    __table_args__ = (
        CheckConstraint("scope IN ('web', 'mcp')"),
        CheckConstraint("token_digest ~ '^[0-9a-f]{64}$'"),
    )


class Restaurant(Base):
    __tablename__ = "restaurants"
    id: Mapped[str] = mapped_column(String(4), primary_key=True)
    name: Mapped[str]
    city: Mapped[str]
    cuisine: Mapped[str]
    raw_description: Mapped[str]
    latitude: Mapped[Decimal] = mapped_column(Numeric(10, 7))
    longitude: Mapped[Decimal] = mapped_column(Numeric(10, 7))
    rating: Mapped[Decimal] = mapped_column(Numeric(2, 1))
    open_hours: Mapped[str]
    is_open: Mapped[bool]
    price_band: Mapped[int]
    __table_args__ = (
        Index("restaurants_city_open", "city", "is_open"),
        CheckConstraint("id ~ '^R[0-9]{3}$'"),
        CheckConstraint(f"city IN {CITIES}"),
        CheckConstraint(
            "latitude BETWEEN -90 AND 90 AND longitude BETWEEN -180 AND 180"
        ),
        CheckConstraint("rating BETWEEN 0 AND 5 AND price_band BETWEEN 1 AND 4"),
    )


class Dish(Base):
    __tablename__ = "dishes"
    id: Mapped[str] = mapped_column(String(5), primary_key=True)
    restaurant_id: Mapped[str] = mapped_column(ForeignKey("restaurants.id"), index=True)
    name: Mapped[str]
    veg_type: Mapped[str]
    jain_friendly: Mapped[bool]
    spice_level: Mapped[int]
    allergens: Mapped[list[str]] = mapped_column(ARRAY(Text))
    price_paise: Mapped[int] = mapped_column(BigInteger)
    prep_minutes: Mapped[int]
    rating: Mapped[Decimal] = mapped_column(Numeric(2, 1))
    __table_args__ = (
        CheckConstraint("id ~ '^D[0-9]{4}$'"),
        CheckConstraint(f"veg_type IN {CATEGORIES}"),
        CheckConstraint("NOT jain_friendly OR veg_type='veg'"),
        CheckConstraint(f"allergens <@ ARRAY{list(ALLERGENS)}::text[]"),
        CheckConstraint("spice_level BETWEEN 0 AND 5 AND rating BETWEEN 0 AND 5"),
        CheckConstraint("price_paise >= 0 AND prep_minutes >= 0"),
    )


class Cart(Base):
    __tablename__ = "carts"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    restaurant_id: Mapped[str | None] = mapped_column(ForeignKey("restaurants.id"))
    status: Mapped[str] = mapped_column(server_default="ACTIVE")
    version: Mapped[int]
    request_limits: Mapped[dict] = mapped_column(JSONB)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
    __table_args__ = (
        Index(
            "one_active_cart",
            "user_id",
            unique=True,
            postgresql_where=text("status='ACTIVE'"),
        ),
        CheckConstraint("version >= 0 AND status IN ('ACTIVE','CHECKED_OUT')"),
    )


class CartItem(Base):
    __tablename__ = "cart_items"
    cart_id: Mapped[UUID] = mapped_column(ForeignKey("carts.id"), primary_key=True)
    dish_id: Mapped[str] = mapped_column(ForeignKey("dishes.id"), primary_key=True)
    quantity: Mapped[int]
    __table_args__ = (CheckConstraint("quantity > 0"),)


class Confirmation(Base):
    __tablename__ = "confirmations"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    cart_id: Mapped[UUID] = mapped_column(ForeignKey("carts.id"))
    cart_version: Mapped[int]
    profile_version: Mapped[int]
    address_id: Mapped[UUID] = mapped_column(ForeignKey("addresses.id"))
    preview_snapshot: Mapped[dict] = mapped_column(JSONB)
    total_paise: Mapped[int] = mapped_column(BigInteger)
    spending_limit_paise: Mapped[int] = mapped_column(BigInteger)
    stage: Mapped[str]
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    __table_args__ = (
        Index("confirmations_owner_expiry", "user_id", "expires_at"),
        CheckConstraint(
            "stage IN ('PREVIEWED','PENDING_HIGH_VALUE_APPROVAL','CONSUMED','INVALIDATED')"
        ),
        CheckConstraint("(stage='CONSUMED') = (consumed_at IS NOT NULL)"),
        CheckConstraint("total_paise >= 0 AND total_paise <= spending_limit_paise"),
    )


class Order(Base):
    __tablename__ = "orders"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    restaurant_id: Mapped[str] = mapped_column(ForeignKey("restaurants.id"))
    confirmation_id: Mapped[UUID] = mapped_column(
        ForeignKey("confirmations.id"), unique=True
    )
    cart_id: Mapped[UUID] = mapped_column(ForeignKey("carts.id"))
    cart_version: Mapped[int]
    total_paise: Mapped[int] = mapped_column(BigInteger)
    delivery_snapshot: Mapped[dict] = mapped_column(JSONB)
    eta_minutes: Mapped[int]
    transition_seconds: Mapped[list[int]] = mapped_column(ARRAY(Integer))
    status: Mapped[str]
    placed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    __table_args__ = (
        Index("orders_owner_time", "user_id", "placed_at"),
        UniqueConstraint("cart_id", "cart_version"),
        CheckConstraint(
            "status IN ('PLACED','ACCEPTED','PREPARING','OUT_FOR_DELIVERY','DELIVERED','CANCELLED')"
        ),
        CheckConstraint("(status='CANCELLED') = (cancelled_at IS NOT NULL)"),
        CheckConstraint("total_paise >= 0 AND eta_minutes >= 0"),
    )


class OrderItem(Base):
    __tablename__ = "order_items"
    order_id: Mapped[UUID] = mapped_column(ForeignKey("orders.id"), primary_key=True)
    dish_id: Mapped[str] = mapped_column(ForeignKey("dishes.id"), primary_key=True)
    purchased_name: Mapped[str]
    quantity: Mapped[int]
    unit_price_paise: Mapped[int] = mapped_column(BigInteger)
    item_snapshot: Mapped[dict] = mapped_column(JSONB)
    __table_args__ = (CheckConstraint("quantity > 0 AND unit_price_paise >= 0"),)


class Conversation(Base):
    __tablename__ = "conversations"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), unique=True)
    state: Mapped[str]
    context: Mapped[dict] = mapped_column(JSONB)
    pending_confirmation_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("confirmations.id")
    )
    recent_messages: Mapped[list] = mapped_column(JSONB)
    revision: Mapped[int]
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    __table_args__ = (
        CheckConstraint("revision >= 0"),
        CheckConstraint(
            "state IN ('IDLE','AWAITING_CLARIFICATION','AWAITING_SELECTION',"
            "'AWAITING_CONFIRMATION','AWAITING_HIGH_VALUE_APPROVAL','ORDER_PLACED')"
        ),
    )


class InferenceUsage(Base):
    __tablename__ = "inference_usage"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    event_id: Mapped[UUID]
    provider: Mapped[str]
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )
    outcome: Mapped[str]
    input_tokens: Mapped[int | None]
    output_tokens: Mapped[int | None]
    duration_ms: Mapped[int | None]
    __table_args__ = (
        UniqueConstraint("user_id", "event_id", "provider"),
        Index("usage_provider_time", "provider", "started_at"),
        Index("usage_user_time", "user_id", "started_at"),
        CheckConstraint("provider IN ('gemini','groq')"),
        CheckConstraint(
            "outcome IN ('reserved','ok','timeout','rate_limit','temporary','rejected','cancelled')"
        ),
    )
