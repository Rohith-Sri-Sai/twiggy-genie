from typing import Literal
from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator
from app.schemas.commerce import UserProfile


class SignupRequest(UserProfile):
    model_config = ConfigDict(extra='forbid')
    email: EmailStr
    password: str = Field(min_length=10, max_length=128)
    address: str = Field(min_length=5, max_length=500)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class ProfilePatch(BaseModel):
    model_config = ConfigDict(extra='forbid')
    address: str | None = Field(default=None, min_length=5, max_length=500)
    diet: Literal['veg', 'jain', 'eggetarian', 'nonveg'] | None = None
    allergens: list[str] | None = Field(default=None, max_length=50)
    city: str | None = Field(default=None, min_length=2, max_length=50)
    budget: int | None = Field(default=None, gt=0)

    @field_validator('address', 'diet', 'allergens', 'city', 'budget')
    @classmethod
    def reject_explicit_null(cls, value):
        if value is None:
            raise ValueError('Field cannot be null')
        return value


class QuantityRequest(BaseModel):
    quantity: int = Field(ge=1, le=20)


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    conversation_id: str | None = Field(default=None, pattern=r'^[a-f0-9]{32}$')
    provider: Literal['gemini', 'groq'] | None = None


class ProviderSwitchRequest(BaseModel):
    conversation_id: str = Field(pattern=r'^[a-f0-9]{32}$')
    provider: Literal['gemini', 'groq']
