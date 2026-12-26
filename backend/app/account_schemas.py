"""Strict inputs and allowlisted outputs for account routes."""
from typing import Annotated

from email_validator import EmailNotValidError, validate_email
from pydantic import (
    AfterValidator, BaseModel, BeforeValidator, ConfigDict, Field, SecretStr,
    StringConstraints, field_validator, model_validator,
)

from .catalog import normalize_allergens, normalize_diet
from .schemas import Diet

City = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)]
Address = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500,
                                           pattern=r"^[^\x00-\x1f\x7f]+$")]
Budget = Annotated[int, Field(ge=0, le=2147483647)]
Preference = Annotated[Diet, BeforeValidator(normalize_diet)]
Allergens = Annotated[
    list[Annotated[str, Field(max_length=64)]], Field(max_length=64),
    AfterValidator(lambda items: sorted(normalize_allergens(items))),
]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, hide_input_in_errors=True)


class Credentials(Input):
    email: str = Field(max_length=320)
    password: SecretStr = Field(exclude=True, repr=False)

    @field_validator("email")
    @classmethod
    def canonical_email(cls, value):
        try:
            return validate_email(value.strip(), check_deliverability=False,
                                  allow_smtputf8=False).ascii_email.lower()
        except EmailNotValidError:
            raise ValueError("Invalid email") from None

    @field_validator("password")
    @classmethod
    def valid_password(cls, secret):
        value = secret.get_secret_value()
        if not value.strip() or len(value.encode()) > 1024:
            raise ValueError("Invalid password")
        return secret


class Preferences(Input):
    city: City
    diet: Preference
    allergens: Allergens = Field(default_factory=list)
    budget: Budget = 500


class Signup(Credentials, Preferences):
    address: Address

    @field_validator("password")
    @classmethod
    def minimum_length(cls, secret):
        if len(secret.get_secret_value()) < 8:
            raise ValueError("Password too short")
        return secret


class ProfilePatch(Input):
    city: City | None = None
    address: Address | None = None
    diet: Preference | None = None
    allergens: Allergens | None = None
    budget: Budget | None = None

    @model_validator(mode="after")
    def supplied_values(self):
        if not self.model_fields_set or any(getattr(self, k) is None for k in self.model_fields_set):
            raise ValueError("Supply at least one non-null profile field")
        return self


class ProfileView(Preferences):
    address: Address | None


class TokenResponse(BaseModel):
    token: str = Field(repr=False)
