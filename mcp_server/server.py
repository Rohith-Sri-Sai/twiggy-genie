
from contextvars import ContextVar
from typing import Any

from mcp.server.fastmcp import FastMCP

from app.core.database import SessionLocal
from app.models import (
    User,
    Restaurant,
    Dish,
)

from app.services import commerce


# Each incoming authenticated MCP request gets its own user token.
current_user_token: ContextVar[str | None] = ContextVar(
    "current_user_token",
    default=None,
)


mcp = FastMCP(
    name="Twiggy Genie",
    instructions=(
        "You are connected to Twiggy Genie's food commerce backend. "
        "Use the tools to search restaurants, inspect menus, manage carts "
        "and process orders. Never claim an order is placed until "
        "place_order succeeds. Always preview an order before placement."
    ),
    stateless_http=True,
    json_response=True,
)


def get_authenticated_user(db) -> User:
    token = current_user_token.get()

    if not token:
        raise ValueError("Missing authenticated user")

    user = db.get(User, token)

    if not user:
        raise ValueError("Invalid user token")

    return user


def serialize_restaurant(restaurant: Restaurant) -> dict[str, Any]:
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
        "allergens": dish.allergens,
        "price": dish.price,
        "prep_minutes": dish.prep_minutes,
        "rating": dish.rating,
    }


@mcp.tool()
async def search_restaurants(
    cuisine: str | None = None,
    open_only: bool = True,
) -> list[dict]:
    """Search restaurants in the authenticated user's city.

    Optionally filter by cuisine and whether the restaurant is open.
    """

    with SessionLocal() as db:
        user = get_authenticated_user(db)

        restaurants = commerce.search_restaurants(
            db=db,
            city=user.city,
            cuisine=cuisine,
            open_only=open_only,
        )

        return [
            serialize_restaurant(r)
            for r in restaurants
        ]


@mcp.tool()
async def get_menu(restaurant_id: str) -> dict:
    """Get all dishes and restaurant information for a restaurant ID."""

    with SessionLocal() as db:
        user = get_authenticated_user(db)

        result = commerce.get_menu(db, restaurant_id)

        return {
            "restaurant": serialize_restaurant(
                result["restaurant"]
            ),
            "dishes": [
                serialize_dish(d)
                for d in result["dishes"]
            ],
        }


@mcp.tool()
async def add_to_cart(
    dish_id: str,
    quantity: int = 1,
) -> dict:
    """Add a dish to the authenticated user's cart.

    The backend validates dietary preferences, allergens,
    restaurant availability and quantity.
    """

    with SessionLocal() as db:
        user = get_authenticated_user(db)

        return commerce.add_to_cart(
            db=db,
            user=user,
            dish_id=dish_id,
            quantity=quantity,
        )


@mcp.tool()
async def view_cart() -> dict:
    """View the authenticated user's current cart and total."""

    with SessionLocal() as db:
        user = get_authenticated_user(db)

        return commerce.view_cart(db, user)


@mcp.tool()
async def preview_order(delivery_address: str) -> dict:
    """Preview the current cart before ordering.

    Returns a confirmation ID. This does not place the order.
    The user must explicitly approve the preview before place_order
    is called. Orders above ₹2,000 require additional confirmation.
    """

    with SessionLocal() as db:
        user = get_authenticated_user(db)

        return commerce.preview_order(
            db=db,
            user=user,
            delivery_address=delivery_address,
        )


@mcp.tool()
async def place_order(confirmation_id: str) -> dict:
    """Place an order using a valid, unexpired preview confirmation ID.

    Only call after the user explicitly approves the preview.
    The backend checks that the cart has not changed.
    """

    with SessionLocal() as db:
        user = get_authenticated_user(db)

        return commerce.place_order(
            db=db,
            user=user,
            confirmation_id=confirmation_id,
        )


@mcp.tool()
async def track_order(order_id: str) -> dict:
    """Track an order belonging to the authenticated user."""

    with SessionLocal() as db:
        user = get_authenticated_user(db)

        return commerce.track_order(
            db=db,
            user=user,
            order_id=order_id,
        )


@mcp.tool()
async def cancel_order(order_id: str) -> dict:
    """Cancel an eligible order belonging to the authenticated user."""

    with SessionLocal() as db:
        user = get_authenticated_user(db)

        return commerce.cancel_order(
            db=db,
            user=user,
            order_id=order_id,
        )


class BearerAuthMiddleware:
    """Validate the bearer token before allowing MCP requests."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers = dict(scope.get("headers", []))
        authorization = headers.get(
            b"authorization", b""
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

        # Validate the token against the users table.
        with SessionLocal() as db:
            user = db.get(User, token)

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


# MCP endpoint: /mcp
mcp_app = mcp.streamable_http_app()

# Protect every MCP HTTP request with the user's bearer token.
app = BearerAuthMiddleware(mcp_app)
