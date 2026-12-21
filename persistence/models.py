"""The five Phase 2 tables. Money is integer paise, times are timezone-aware."""

from datetime import datetime
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    String,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY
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
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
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
        Index("one_default_address", "user_id", unique=True, postgresql_where=text("is_default")),
        CheckConstraint(f"city IN {CITIES}"),
        CheckConstraint("latitude BETWEEN -90 AND 90 AND longitude BETWEEN -180 AND 180"),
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
        CheckConstraint("latitude BETWEEN -90 AND 90 AND longitude BETWEEN -180 AND 180"),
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
