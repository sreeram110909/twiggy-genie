"""Shared REST and MCP validation and allowlisted commerce responses. Money on the wire is INR."""

from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field, StrictBool, model_validator

from .schemas import Allergies, Diet, Input, Rupees

DishId = Annotated[str, Field(pattern=r"^D[0-9]{4}$")]
Quantity = Annotated[int, Field(strict=True, ge=1)]
Spice = Annotated[int, Field(strict=True, ge=0, le=5)]
Rating = Annotated[Decimal, Field(ge=0, le=5, allow_inf_nan=False)]
Text = Annotated[str, Field(min_length=1, max_length=100, pattern=r"^[^\x00]+$")]


class Constraints(Input):
    diet: Diet | None = None
    exclude_allergens: Allergies | None = None
    max_total: Rupees | None = None
    strict_total: StrictBool = False
    max_eta_minutes: Annotated[int, Field(strict=True, ge=0, le=1440)] | None = None

    @model_validator(mode="after")
    def validate_limits(self):
        if any(getattr(self, k) is None for k in self.model_fields_set):
            raise ValueError("Omit unused fields")
        if "strict_total" in self.model_fields_set and self.max_total is None:
            raise ValueError("Supply the corresponding total")
        return self

    def requested(self):
        values = self.model_dump(include=set(Constraints.model_fields), exclude_unset=True)
        if "max_total" in values:
            values["max_total_paise"] = int(values.pop("max_total") * 100)
        return values


class Search(Constraints):
    quantity: Quantity = 1
    query: Text | None = None
    cuisine: Text | None = None
    max_price: Rupees | None = None
    min_rating: Rating | None = None
    min_dish_rating: Rating | None = None
    min_spice: Spice | None = None
    max_spice: Spice | None = None
    switch: StrictBool = False
    replace_dish_id: DishId | None = None

    @model_validator(mode="after")
    def coherent_filters(self):
        if (
            self.switch
            and self.replace_dish_id
            or (self.min_spice or 0) > (5 if self.max_spice is None else self.max_spice)
        ):
            raise ValueError("Conflicting search options")
        return self

    def filters(self):
        values = self.model_dump(
            exclude_none=True,
            include={"query", "cuisine", "min_rating", "min_dish_rating", "min_spice", "max_spice"},
        )
        if self.max_price is not None:
            values["max_price_paise"] = int(self.max_price * 100)
        return values


class Versioned(Constraints):
    expected_version: Annotated[int, Field(strict=True, ge=0)] | None = None
    revise_limits: StrictBool = False


class Preview(Versioned):
    decline_confirmation_id: UUID | None = None

    @model_validator(mode="after")
    def decline_only(self):
        if self.decline_confirmation_id and len(self.model_fields_set) != 1:
            raise ValueError("Decline a confirmation separately")
        return self


class Edit(Versioned):
    dish_id: DishId
    quantity: Quantity = 1
    operation: Literal["add", "set", "remove", "replace", "switch"] = "add"
    replace_dish_id: DishId | None = None

    @model_validator(mode="after")
    def check_operation(self):
        if (self.operation == "replace") != (self.replace_dish_id is not None):
            raise ValueError("Replacement requires exactly one target")
        if self.operation == "set" and "quantity" not in self.model_fields_set:
            raise ValueError("Set requires a quantity")
        if self.operation == "remove" and (
            "quantity" in self.model_fields_set or self.revise_limits or self.requested()
        ):
            raise ValueError("Remove a full line without changing its limits")
        return self


class MenuInput(Input):
    restaurant_id: Annotated[str, Field(pattern=r"^R[0-9]{3}$")]
    query: Text | None = None
    quantity: Quantity = 1
    switch: StrictBool = False
    eligible_only: StrictBool = True


class OrderInput(Input):
    order_id: UUID


class Placement(Input):
    confirmation_id: UUID
    high_value_approved: StrictBool = False


class RestaurantInfo(Input):
    restaurant_id: str
    name: str
    city: str
    cuisine: str
    rating: str
    is_open: bool
    open_hours: str
    price_band: int


class DishInfo(Input):
    dish_id: str
    name: str
    veg_type: str
    jain_friendly: bool
    allergens: list[str]
    spice_level: int
    unit_price: str
    rating: str
    prep_minutes: int
    eta_minutes: int


class Match(DishInfo):
    basket_total: str
    basket_eta_minutes: int
    issue: str | None


class Menu(RestaurantInfo):
    dishes: list[Match]


class Line(DishInfo):
    quantity: int
    line_total: str


class Limits(Input):
    diet: str
    exclude_allergens: list[str]
    max_total: str
    strict_total: bool
    max_eta_minutes: int | None


class Destination(Input):
    city: str
    estimated: bool


class Outcome(Input):
    status: str
    message: str | None = None
    dish_id: str | None = None
    attempted_total: str | None = None
    limit: str | None = None
    strict_total: bool | None = None
    excess: str | None = None
    minimum_reduction: str | None = None
    eta_minutes: int | None = None


class Receipt(Input):
    version: int
    restaurant: RestaurantInfo | None
    items: list[Line]
    total: str
    currency: Literal["INR"]
    eta_minutes: int
    limits: Limits
    destination: Destination
    issues: list[Outcome]


class Discovery(Outcome):
    restaurants: list[Menu] | None = None
    limits: Limits | None = None
    version: int | None = None


class BasketResult(Outcome):
    cart: Receipt | None = None
    version: int | None = None
    confirmation_id: UUID | None = None
    expires_at: datetime | None = None
    estimated_arrival: datetime | None = None
    high_value: bool | None = None
    alternative: Menu | None = None


class OrderResult(Outcome):
    confirmation_id: UUID | None = None
    expires_at: datetime | None = None
    issues: list[Outcome] | None = None
    order_id: UUID | None = None
    order_status: str | None = None
    restaurant_id: str | None = None
    total: str | None = None
    currency: Literal["INR"] | None = None
    items: list[Line] | None = None
    placed_at: datetime | None = None
    cancelled_at: datetime | None = None
    can_cancel: bool | None = None
    cancel_before: datetime | None = None
