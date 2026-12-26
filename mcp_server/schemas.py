"""Field-level MCP output contracts; business logic remains in commerce services."""
from datetime import datetime
from typing import Literal
from typing_extensions import NotRequired, TypedDict


class ProfileResult(TypedDict):
    email: str | None
    address: str | None
    diet: Literal['veg', 'jain', 'eggetarian', 'nonveg']
    allergens: list[str]
    city: str
    budget: int


class RestaurantSummary(TypedDict):
    id: str
    name: str
    city: str
    cuisine: str
    rating: float
    is_open: bool
    price_band: int


class RestaurantResult(RestaurantSummary):
    eligible_dish_count: int
    minimum_eligible_price: int | None
    estimated_eta_minutes: int | None
    eta_basis: str


class DishResult(TypedDict):
    id: str
    restaurant_id: str
    name: str
    veg_type: Literal['veg', 'egg', 'nonveg']
    jain_friendly: bool
    spice_level: int
    allergens: list[str]
    price: int
    prep_minutes: int
    rating: float
    eligible_for_user: bool


class MenuResult(TypedDict):
    restaurant: RestaurantSummary
    dishes: list[DishResult]


class CartLine(TypedDict):
    dish_id: str
    name: str
    quantity: int
    unit_price: int
    line_total: int


class CartResult(TypedDict):
    cart_id: str
    items: list[CartLine]
    total: int
    budget: int
    within_budget: bool


class PreviewResult(TypedDict):
    confirmation_id: str
    expires_at: datetime
    delivery_address: str
    items: list[CartLine]
    total: int
    within_budget: bool
    requires_explicit_confirmation: bool
    additional_confirmation_required: bool
    message: str


class PlacementResult(TypedDict):
    total: int
    delivery_address: str
    message: str
    # FastMCP materializes omitted optional keys as null in structuredContent.
    order_id: NotRequired[str | None]
    status: NotRequired[str | None]
    confirmation_id: NotRequired[str | None]
    expires_at: NotRequired[datetime | None]
    additional_confirmation_required: NotRequired[bool | None]


class TrackedOrder(TypedDict):
    order_id: str
    status: str
    total: int
    delivery_address: str
    created_at: datetime


class CancelledOrder(TypedDict):
    order_id: str
    status: str
