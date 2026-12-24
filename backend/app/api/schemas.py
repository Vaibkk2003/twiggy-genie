"""Pydantic request/response models for the auth + profile API."""
from typing import Annotated

from pydantic import BaseModel, BeforeValidator, ConfigDict, EmailStr, Field, field_validator

from app.domain import Diet, normalize_allergens, normalize_city, normalize_diet

DietField = Annotated[Diet, BeforeValidator(normalize_diet)]
AllergenList = Annotated[list[str], BeforeValidator(normalize_allergens), Field(max_length=20)]
CityField = Annotated[str, BeforeValidator(normalize_city)]
Budget = Annotated[int, Field(gt=0, le=100_000)]


class AddressIn(BaseModel):
    label: str = Field("Home", min_length=1, max_length=50)
    line1: str = Field(..., min_length=3, max_length=300)
    city: CityField
    lat: float | None = Field(None, ge=-90, le=90)    # optional: defaults to city centre
    lng: float | None = Field(None, ge=-180, le=180)
    is_default: bool = False


class AddressPatch(BaseModel):
    label: str | None = Field(None, min_length=1, max_length=50)
    line1: str | None = Field(None, min_length=3, max_length=300)
    city: CityField | None = None
    lat: float | None = Field(None, ge=-90, le=90)
    lng: float | None = Field(None, ge=-180, le=180)
    is_default: bool | None = None


class AddressOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    label: str
    line1: str
    city: str
    lat: float
    lng: float
    is_default: bool


class SignupIn(BaseModel):
    email: EmailStr
    password: str = Field(..., min_length=8, max_length=72)
    name: str = Field(..., min_length=1, max_length=100)
    diet: DietField = Diet.VEG
    allergens: AllergenList = []
    default_budget: Budget | None = None
    address: AddressIn | None = None

    @field_validator("password")
    @classmethod
    def password_bytes(cls, v: str) -> str:
        if len(v.encode("utf-8")) > 72:
            raise ValueError("password must be at most 72 bytes")
        return v


class LoginIn(BaseModel):
    email: EmailStr
    password: str = Field(..., min_length=1, max_length=200)


class ProfilePatch(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=100)
    diet: DietField | None = None
    allergens: AllergenList | None = None
    default_budget: Budget | None = None
    clear_default_budget: bool = False


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    email: str
    name: str
    diet: Diet
    allergens: list[str]
    default_budget: int | None
    is_eval: bool
    addresses: list[AddressOut]


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    user: UserOut


class EvalTokenIn(BaseModel):
    """All optional: lets an eval harness create a user matching an intent's profile."""
    diet: DietField = Diet.VEG
    allergens: AllergenList = []
    city: CityField = "Bengaluru"
    budget: Budget | None = None
