
from pydantic import BaseModel, Field
from typing import Literal


class UserProfile(BaseModel):
    diet: Literal["veg", "jain", "eggetarian", "nonveg"]
    allergens: list[str] = Field(default_factory=list)
    city: str = Field(min_length=2, max_length=50)
    budget: int = Field(default=500, gt=0)


class AddCartItemRequest(BaseModel):
    dish_id: str
    quantity: int = Field(default=1, ge=1, le=20)


class PreviewOrderRequest(BaseModel):
    delivery_address: str = Field(min_length=5, max_length=500)


class PlaceOrderRequest(BaseModel):
    confirmation_id: str
