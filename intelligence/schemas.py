"""Model suggestions are separate from trusted decisions and checkout records."""

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

State = Literal[
    "IDLE",
    "AWAITING_CLARIFICATION",
    "AWAITING_SELECTION",
    "AWAITING_CONFIRMATION",
    "AWAITING_HIGH_VALUE_APPROVAL",
    "ORDER_PLACED",
]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class FoodLine(Strict):
    model_config = ConfigDict(strict=True)
    query: str
    quantity: int


class Intent(Strict):
    model_config = ConfigDict(strict=True)
    intent: Literal[
        "search",
        "menu",
        "add",
        "set",
        "remove",
        "replace",
        "cart",
        "preview",
        "select",
        "track",
        "cancel",
        "limits",
        "clarify",
        "unsupported",
    ]
    query: str | list[FoodLine] | None
    reference: str | None
    quantity: int | None
    preference: Literal["spicy", "milder", "cheaper", "fast", "light", "none"]
    language: Literal["en", "hi"]


class Operation(Strict):
    name: Literal["add_to_cart", "preview_order", "place_order", "cancel_order"]
    arguments: dict


class SearchContext(Strict):
    by_rating: bool = False
    foods: list[str] = Field(default_factory=list, max_length=8)
    query: str | None
    category: str | None
    quantity: int = Field(ge=1, le=99)


class Memory(Strict):
    last_search: SearchContext | None = None
    limits: dict = Field(default_factory=dict)
    filters: dict = Field(default_factory=dict)
    options: list[dict] = Field(default_factory=list, max_length=5)
    question: str | None = None
    unresolved_allergy: str | None = None
    proposal: dict | None = None
    last_dish: str | None = None
    order_id: UUID | None = None
    receipt: dict | None = None
    decision: UUID | None = None
    operation: Operation | None = None
    events: list[UUID] = Field(default_factory=list, max_length=32)
    active: UUID | None = None
    language: Literal["en", "hi"] = "en"
    version: int = 0


class Thread(Strict):
    revision: int = 0
    state: State = "IDLE"
    confirmation: UUID | None = None
    memory: Memory = Field(default_factory=Memory)
    messages: list[dict] = Field(default_factory=list, max_length=8)
