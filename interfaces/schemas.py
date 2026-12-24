"""Typed HTTP inputs. Public money is rupees. PostgreSQL receives only paise."""

from decimal import Decimal
from typing import Annotated
from uuid import UUID

from pydantic import (
    AfterValidator,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    SecretStr,
    StringConstraints,
    model_validator,
)

from persistence.models import ALLERGENS, CITIES, DIETS


def money(value):
    if type(value) not in (int, Decimal):
        raise ValueError("Expected a JSON number")
    value = Decimal(value)
    if (
        not value.is_finite()
        or value < 0
        or value > Decimal("92233720368547758.07")
        or value.as_tuple().exponent < -2
    ):
        raise ValueError("Expected non-negative rupees with at most two decimal places")
    return value if value else Decimal(0)


def city(value: str) -> str:
    for supported in CITIES:
        if value.strip().casefold() == supported.casefold():
            return supported
    raise ValueError("Unsupported city")


def allergens(values: list[str]):
    aliases = {"peanuts": "peanut", "tree_nuts": "tree_nut", "eggs": "egg", "soya": "soy"}
    result = set()
    for item in values:
        label = item.strip().lower().replace(" ", "_").replace("-", "_")
        label = aliases.get(label, label)
        if label not in ALLERGENS:
            raise ValueError("Unsupported allergen")
        result.add(label)
    return sorted(result)


Diet = Annotated[str, Field(pattern="^(" + "|".join(DIETS) + ")$")]
City = Annotated[str, AfterValidator(city)]
Allergies = Annotated[list[str], Field(max_length=32), AfterValidator(allergens)]
Rupees = Annotated[Decimal, BeforeValidator(money)]
Username = Annotated[
    str, StringConstraints(strip_whitespace=True, pattern=r"^[a-zA-Z0-9_.-]{3,64}$", to_lower=True)
]
Label = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=64, pattern=r"^[^\x00]+$"),
]
Street = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=512, pattern=r"^[^\x00]+$"),
]


def coordinate(value):
    if type(value) not in (int, Decimal):
        raise ValueError("Expected a JSON number")
    value = Decimal(value)
    if not value.is_finite() or value.as_tuple().exponent < -7 or value.copy_abs() > 180:
        raise ValueError("Invalid coordinate")
    return value if value else Decimal(0)


Latitude = Annotated[Decimal, BeforeValidator(coordinate), Field(ge=-90, le=90)]
Longitude = Annotated[Decimal, BeforeValidator(coordinate), Field(ge=-180, le=180)]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Preferences(Input):
    diet: Diet
    allergens: Allergies
    budget: Rupees = Decimal("500")

    def stored(self):
        return dict(diet=self.diet, allergens=self.allergens, budget_paise=int(self.budget * 100))


class Evaluation(Preferences):
    budget: Rupees = Field(...)
    city: City


class Credentials(Input):
    username: Username
    password: SecretStr = Field(min_length=15, max_length=128)


class AddressInput(Input):
    label: Label
    address_text: Street
    city: City
    latitude: Latitude
    longitude: Longitude


class Signup(Credentials, Preferences):
    address: AddressInput


class Partial(Input):
    @model_validator(mode="after")
    def require_change(self):
        if not self.model_fields_set or any(
            getattr(self, k) is None for k in self.model_fields_set
        ):
            raise ValueError("Supply at least one field and omit unused fields")
        return self


class Taste(Input):
    likes: str = Field(max_length=100)
    dislikes: str = Field(max_length=100)
    spice: str = Field(pattern=r"^[1-5]?$")


class ProfilePatch(Partial):
    taste: Taste | None = None
    diet: Diet | None = None
    allergens: Allergies | None = None
    budget: Rupees | None = None

    def stored(self):
        updates = self.model_dump(exclude_unset=True)
        if "budget" in updates:
            updates["budget_paise"] = int(updates.pop("budget") * 100)
        return updates


class NewAddress(AddressInput):
    is_default: bool = Field(False, strict=True)


class AddressPatch(Partial):
    label: Label | None = None
    address_text: Street | None = None
    city: City | None = None
    latitude: Latitude | None = None
    longitude: Longitude | None = None
    is_default: bool | None = Field(None, strict=True)

    @model_validator(mode="after")
    def check_location(self):
        if self.is_default is False:
            raise ValueError("Select another default address instead")
        if self.city is not None and (self.latitude is None or self.longitude is None):
            raise ValueError("Include both coordinates when changing cities")
        return self


class TokenResponse(BaseModel):
    token: str


class PersonalToken(TokenResponse):
    token_id: UUID


class SavedAddress(AddressInput):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    is_default: bool


class ProfileResponse(BaseModel):
    taste: Taste
    username: str
    diet: str
    allergens: list[str]
    budget: Decimal
    profile_version: int
    addresses: list[SavedAddress]
