from typing import Literal
from uuid import UUID

from pydantic import Field, model_validator

from .commerce_schemas import Edit
from .schemas import Input


class BasketEdit(Edit):
    expected_version: int = Field(strict=True, ge=0)
    revise_limits: Literal[False] = False


class ChatEvent(Input):
    basket_edit: BasketEdit | None = None
    event_id: UUID
    expected_revision: int = Field(strict=True, ge=0)
    ai_consent: bool = Field(default=False, strict=True)
    message: str | None = Field(default=None, min_length=1, max_length=1500)
    action: Literal["approve", "decline", "select", "retry"] | None = None
    decision_id: UUID | None = None
    option: int | None = Field(default=None, strict=True, ge=1, le=5)

    @model_validator(mode="after")
    def valid_event(self):
        if self.basket_edit is not None:
            if self.model_fields_set - {"basket_edit", "event_id", "expected_revision"}:
                raise ValueError("Send a basket edit separately")
            return self
        if self.ai_consent and not self.message:
            raise ValueError("Consent applies only to a message")
        if bool(self.action) == bool(self.message and self.message.strip()):
            raise ValueError("Supply exactly one action or message")
        if bool(self.action) != bool(self.decision_id) or (self.action == "select") != (
            self.option is not None
        ):
            raise ValueError("Action reference required")
        if self.action and self.message is not None:
            raise ValueError("Mixed input")
        return self
