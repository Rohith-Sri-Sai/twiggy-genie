from contextvars import ContextVar
from typing import Any

from fastapi import HTTPException
from mcp.server.fastmcp import FastMCP
from starlette.responses import JSONResponse

from app.core.database import SessionLocal
from app.models import User, Restaurant, Dish
from app.services import commerce
from app.api.auth import resolve_user, profile
from mcp_server.schemas import (ProfileResult, RestaurantResult, MenuResult,
    CartResult, PreviewResult, PlacementResult, TrackedOrder, CancelledOrder)
from mcp_server.config import transport_security


# Authenticated user context for each MCP request.
current_user_token: ContextVar[str | None] = ContextVar(
    "current_user_token",
    default=None,
)


mcp = FastMCP(
    name="Twiggy Genie",
    instructions=(
        "You are connected to Twiggy Genie's food commerce backend. "
        "Use tools for all restaurant, menu, cart and order information. "
        "Never invent database changes or claim an operation succeeded "
        "without a successful tool response. "
        "After every cart mutation, call view_cart and report its result. "
        "Always preview an order before placement. "
        "Never claim an order is placed until place_order succeeds."
    ),
    stateless_http=True,
    json_response=True,
    transport_security=transport_security(),
)


# ============================================================
# AUTHENTICATION
# ============================================================

@mcp.custom_route('/health', methods=['GET'])
async def health(request):
    return JSONResponse({'status': 'healthy'})

def get_authenticated_user(db) -> User:
    token = current_user_token.get()

    if not token:
        raise ValueError("Missing authenticated user")

    user = resolve_user(db, token)

    if not user:
        raise ValueError("Invalid user token")

    return user


# ============================================================
# SERIALIZATION
# ============================================================

def serialize_restaurant(
    restaurant: Restaurant,
) -> dict[str, Any]:
    return {
        "id": restaurant.id,
        "name": restaurant.name,
        "city": restaurant.city,
        "cuisine": restaurant.cuisine,
        "rating": restaurant.rating,
        "is_open": restaurant.is_open,
        "price_band": restaurant.price_band,
    }


def serialize_dish(dish: Dish) -> dict[str, Any]:
    return {
        "id": dish.id,
        "restaurant_id": dish.restaurant_id,
        "name": dish.name,
        "veg_type": dish.veg_type,
        "jain_friendly": dish.jain_friendly,
        "spice_level": dish.spice_level,
        "allergens": dish.allergens or [],
        "price": dish.price,
        "prep_minutes": dish.prep_minutes,
        "rating": dish.rating,
    }


def is_eligible_for_user(user: User, dish: Dish) -> bool:
    """Return whether a dish satisfies the user's diet and allergens."""

    try:
        commerce.check_dish_eligibility(user, dish)
        return True
    except HTTPException:
        return False


# ============================================================
# RESTAURANT SEARCH
# ============================================================

@mcp.tool()
async def get_profile() -> ProfileResult:
    """Read the authenticated user's current diet, allergens, city, budget and address."""
    with SessionLocal() as db:
        return profile(get_authenticated_user(db))


@mcp.tool()
async def search_restaurants(
    cuisine: str | None = None,
    open_only: bool = True,
    pure_veg: bool = False,
    max_price: int | None = None,
    min_rating: float | None = None,
    max_eta_minutes: int | None = None,
) -> list[RestaurantResult]:
    """
    Search restaurants in the authenticated user's city.

    Only restaurants with at least one dish compatible with the
    user's registered dietary preferences and allergens are returned.
    Ordinary vegetarian searches include mixed-menu restaurants.
    Set pure_veg=true ONLY for explicit pure/100% vegetarian requests.
    max_price is a per-dish ceiling, not a restaurant price band.
    ETA is prep plus estimated travel to the user's city centre, not live routing.
    """

    with SessionLocal() as db:
        user = get_authenticated_user(db)

        restaurants = commerce.search_restaurants(
            db=db,
            city=user.city,
            cuisine=cuisine,
            open_only=open_only,
            user=user,
            pure_veg=pure_veg,
            max_price=max_price,
            min_rating=min_rating,
            max_eta_minutes=max_eta_minutes,
        )

        results = []

        for restaurant in restaurants:
            restaurant_data = serialize_restaurant(restaurant)
            restaurant_data.update(commerce.restaurant_search_details(
                restaurant, user, max_price, max_eta_minutes,
            ))

            results.append(restaurant_data)

        return results


# ============================================================
# MENU
# ============================================================

@mcp.tool()
async def get_menu(restaurant_id: str) -> MenuResult:
    """
    Get a restaurant's menu and mark each dish's dietary eligibility.
    """

    with SessionLocal() as db:
        user = get_authenticated_user(db)

        result = commerce.get_menu(db, restaurant_id)

        dishes = []

        for dish in result["dishes"]:
            dish_data = serialize_dish(dish)
            dish_data["eligible_for_user"] = (
                is_eligible_for_user(user, dish)
            )
            dishes.append(dish_data)

        return {
            "restaurant": serialize_restaurant(
                result["restaurant"]
            ),
            "dishes": dishes,
        }


# ============================================================
# ADD TO CART
# ============================================================

@mcp.tool()
async def add_to_cart(
    dish_id: str,
    quantity: int = 1,
) -> CartResult:
    """
    Add a dish to the cart.

    This operation is additive. If the dish already exists,
    its quantity increases by the requested amount.
    """

    with SessionLocal() as db:
        user = get_authenticated_user(db)

        return commerce.add_to_cart(
            db=db,
            user=user,
            dish_id=dish_id,
            quantity=quantity,
        )


# ============================================================
# SET EXACT CART QUANTITY
# ============================================================

@mcp.tool()
async def set_cart_quantity(
    dish_id: str,
    quantity: int,
) -> CartResult:
    """
    Set a dish's cart quantity to an exact value between 1 and 20.

    This replaces the existing quantity instead of adding to it.
    """

    with SessionLocal() as db:
        user = get_authenticated_user(db)

        return commerce.set_cart_quantity(
            db=db,
            user=user,
            dish_id=dish_id,
            quantity=quantity,
        )


# ============================================================
# REMOVE CART QUANTITY
# ============================================================

@mcp.tool()
async def remove_from_cart(
    dish_id: str,
    quantity: int = 1,
) -> CartResult:
    """
    Remove a specified number of units from a cart item.

    Defaults to removing one unit.
    If quantity equals the existing quantity, the dish is deleted.
    """

    with SessionLocal() as db:
        user = get_authenticated_user(db)

        return commerce.remove_from_cart(
            db=db,
            user=user,
            dish_id=dish_id,
            quantity=quantity,
        )


# ============================================================
# CLEAR CART
# ============================================================

@mcp.tool()
async def clear_cart() -> CartResult:
    """Remove all items from the authenticated user's cart."""

    with SessionLocal() as db:
        user = get_authenticated_user(db)

        return commerce.clear_cart(
            db=db,
            user=user,
        )


# ============================================================
# VIEW CART
# ============================================================

@mcp.tool()
async def view_cart() -> CartResult:
    """Return the actual current cart contents and total."""

    with SessionLocal() as db:
        user = get_authenticated_user(db)

        return commerce.view_cart(db, user)


# ============================================================
# ORDER PREVIEW
# ============================================================

@mcp.tool()
async def preview_order(
    delivery_address: str,
) -> PreviewResult:
    """
    Preview the current cart before ordering.

    This does not place the order. The user must explicitly
    approve the preview before place_order is called.
    Orders above ₹2,000 require additional confirmation.
    """

    with SessionLocal() as db:
        user = get_authenticated_user(db)

        return commerce.preview_order(
            db=db,
            user=user,
            delivery_address=delivery_address,
        )


# ============================================================
# PLACE ORDER
# ============================================================

@mcp.tool()
async def place_order(
    confirmation_id: str,
) -> PlacementResult:
    """
    Place an order using a valid, unexpired preview confirmation.

    Only call after explicit user approval. The backend verifies
    that the cart has not changed since the preview.
    Above ₹2,000, the first call does NOT place an order: it returns
    additional_confirmation_required and a NEW confirmation_id.
    Ask the user again before calling with the new ID. Never auto-retry it.
    """

    with SessionLocal() as db:
        user = get_authenticated_user(db)

        return commerce.place_order(
            db=db,
            user=user,
            confirmation_id=confirmation_id,
        )


# ============================================================
# TRACK ORDER
# ============================================================

@mcp.tool()
async def track_order(
    order_id: str,
) -> TrackedOrder:
    """Track an order belonging to the authenticated user."""

    with SessionLocal() as db:
        user = get_authenticated_user(db)

        return commerce.track_order(
            db=db,
            user=user,
            order_id=order_id,
        )


# ============================================================
# CANCEL ORDER
# ============================================================

@mcp.tool()
async def cancel_order(
    order_id: str,
) -> CancelledOrder:
    """Cancel an eligible order belonging to the authenticated user."""

    with SessionLocal() as db:
        user = get_authenticated_user(db)

        return commerce.cancel_order(
            db=db,
            user=user,
            order_id=order_id,
        )


# ============================================================
# BEARER AUTHENTICATION MIDDLEWARE
# ============================================================

class BearerAuthMiddleware:
    """Validate the bearer token before allowing MCP requests."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        if scope.get('path') == '/health' and scope.get('method') == 'GET':
            await self.app(scope, receive, send)
            return

        headers = dict(scope.get("headers", []))

        authorization = headers.get(
            b"authorization",
            b"",
        ).decode("utf-8")

        scheme, separator, token = authorization.partition(" ")

        if (
            not separator
            or scheme.lower() != "bearer"
            or not token.strip()
        ):
            await self.send_unauthorized(send)
            return

        token = token.strip()

        # Validate token against the users table.
        with SessionLocal() as db:
            user = resolve_user(db, token)

            if not user:
                await self.send_unauthorized(send)
                return

        context_token = current_user_token.set(token)

        try:
            await self.app(scope, receive, send)
        finally:
            current_user_token.reset(context_token)

    @staticmethod
    async def send_unauthorized(send):
        body = b'{"detail":"Invalid or missing bearer token"}'

        await send({
            "type": "http.response.start",
            "status": 401,
            "headers": [
                (b"content-type", b"application/json"),
                (b"content-length", str(len(body)).encode()),
            ],
        })

        await send({
            "type": "http.response.body",
            "body": body,
        })


# ============================================================
# MCP APPLICATION
# ============================================================

# MCP endpoint: /mcp
mcp_app = mcp.streamable_http_app()

# Protect every MCP HTTP request with bearer authentication.
app = BearerAuthMiddleware(mcp_app)
