from datetime import datetime, timedelta, timezone
import secrets
import math

from fastapi import HTTPException
from sqlalchemy import select, delete
from sqlalchemy.orm import Session, selectinload

from app.models import (
    User,
    Restaurant,
    Dish,
    Cart,
    CartItem,
    Order,
    OrderItem,
    OrderConfirmation,
)
from app.simulator.orders import advance_order


# ============================================================
# USER AND CART INITIALIZATION
# ============================================================

def create_user(db: Session, profile: dict) -> tuple[User, str]:
    token = secrets.token_hex(16)

    user = User(
        id=token,
        diet=profile["diet"],
        allergens=profile.get("allergens", []),
        city=profile["city"],
        budget=profile.get("budget", 500),
    )

    try:
        db.add(user)
        db.flush()

        cart = Cart(user_id=user.id)
        db.add(cart)

        db.commit()
        db.refresh(user)

        return user, token

    except Exception:
        db.rollback()
        raise


def get_user_cart(db: Session, user_id: str) -> Cart:
    cart = db.scalar(
        select(Cart).where(
            Cart.user_id == user_id,
            Cart.status == "active",
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )

    if not cart:
        raise HTTPException(404, "Active cart not found")

    return cart


# ============================================================
# RESTAURANT AND MENU OPERATIONS
# ============================================================

# Approximate city-centre destinations until the caller supplies geocoded addresses.
CITY_CENTRES = {
    "bengaluru": (12.9716, 77.5946), "mumbai": (19.0760, 72.8777),
    "delhi": (28.6139, 77.2090), "hyderabad": (17.3850, 78.4867),
    "chennai": (13.0827, 80.2707), "pune": (18.5204, 73.8567),
}


def estimate_delivery_eta(lat, lng, prep_minutes, destination_lat, destination_lng):
    """Haversine distance with a 1.3 road multiplier, 18 km/h, minimum 5 min."""
    lat1, lon1, lat2, lon2 = map(math.radians, (lat, lng, destination_lat, destination_lng))
    a = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    distance = 6371 * 2 * math.asin(math.sqrt(min(1, max(0, a))))
    travel = max(5, math.ceil(distance * 1.3 / 18 * 60))
    return {"prep_minutes": prep_minutes, "travel_minutes": travel,
            "eta_minutes": prep_minutes + travel, "distance_km": round(distance, 2),
            "estimated": True, "destination_basis": "city_centre"}


def restaurant_search_details(restaurant, user=None, max_price=None, max_eta_minutes=None):
    destination = CITY_CENTRES.get(restaurant.city.casefold())
    matches = []
    for dish in restaurant.dishes:
        if user is not None:
            try:
                check_dish_eligibility(user, dish)
            except HTTPException:
                continue
        if max_price is not None and dish.price > max_price:
            continue
        eta = estimate_delivery_eta(restaurant.lat, restaurant.lng, dish.prep_minutes, *destination) if destination else None
        if max_eta_minutes is not None and (eta is None or eta["eta_minutes"] > max_eta_minutes):
            continue
        matches.append((dish, eta))
    etas = [eta["eta_minutes"] for _, eta in matches if eta]
    return {"eligible_dish_count": len(matches),
            "minimum_eligible_price": min((dish.price for dish, _ in matches), default=None),
            "estimated_eta_minutes": min(etas, default=None),
            "eta_basis": "prep_plus_distance_to_city_centre"}

def search_restaurants(
    db: Session,
    city: str,
    cuisine: str | None = None,
    open_only: bool = True,
    *,
    user: User | None = None,
    pure_veg: bool = False,
    max_price: int | None = None,
    min_rating: float | None = None,
    max_eta_minutes: int | None = None,
):
    query = select(Restaurant).where(
        Restaurant.city.ilike(city)
    )

    if cuisine:
        query = query.where(
            Restaurant.cuisine.ilike(f"%{cuisine}%")
        )

    if open_only:
        query = query.where(Restaurant.is_open.is_(True))

    if min_rating is not None:
        query = query.where(Restaurant.rating >= min_rating)

    restaurants = db.scalars(
        query.options(selectinload(Restaurant.dishes))
        .order_by(Restaurant.rating.desc(), Restaurant.id)
    ).all()

    results = []
    for restaurant in restaurants:
        # Ordinary veg discovery means eligible dishes, not a veg-only kitchen.
        if pure_veg and (
            not restaurant.dishes
            or any(dish.veg_type != "veg" for dish in restaurant.dishes)
        ):
            continue
        if not restaurant_search_details(restaurant, user, max_price, max_eta_minutes)["eligible_dish_count"]:
            continue
        results.append(restaurant)
    return results


def get_menu(db: Session, restaurant_id: str):
    restaurant = db.get(Restaurant, restaurant_id)

    if not restaurant:
        raise HTTPException(404, "Restaurant not found")

    dishes = db.scalars(
        select(Dish)
        .where(Dish.restaurant_id == restaurant_id)
        .order_by(Dish.rating.desc())
    ).all()

    return {
        "restaurant": restaurant,
        "dishes": dishes,
    }


# ============================================================
# DIETARY AND ALLERGEN VALIDATION
# ============================================================

def check_dish_eligibility(user: User, dish: Dish):
    if user.diet == "veg" and dish.veg_type != "veg":
        raise HTTPException(
            400,
            "Dish does not match your vegetarian profile",
        )

    if user.diet == "jain":
        if dish.veg_type != "veg" or not dish.jain_friendly:
            raise HTTPException(
                400,
                "Dish is not Jain-friendly",
            )

    if user.diet == "eggetarian" and dish.veg_type == "nonveg":
        raise HTTPException(
            400,
            "Non-vegetarian dishes are not allowed",
        )

    # Canonicalize common spellings; matching must not depend on case or spaces.
    aliases = {"peanuts": "peanut", "tree nuts": "tree_nut", "tree nut": "tree_nut",
               "tree_nuts": "tree_nut", "eggs": "egg", "dairy": "milk",
               "soybeans": "soy", "soya": "soy"}
    def canonical(value):
        normalized = value.strip().casefold()
        return aliases.get(normalized, normalized)

    user_allergens = {canonical(value) for value in (user.allergens or [])}
    dish_allergens = {canonical(value) for value in (dish.allergens or [])}

    conflicts = user_allergens.intersection(dish_allergens)

    if conflicts:
        raise HTTPException(
            400,
            f"Dish contains your allergen(s): "
            f"{', '.join(sorted(conflicts))}",
        )


# ============================================================
# ADD ITEMS TO CART
# ============================================================

def add_to_cart(
    db: Session,
    user: User,
    dish_id: str,
    quantity: int,
):
    if quantity < 1 or quantity > 20:
        raise HTTPException(
            400,
            "Quantity must be between 1 and 20",
        )

    dish = db.get(Dish, dish_id)

    if not dish:
        raise HTTPException(404, "Dish not found")

    check_dish_eligibility(user, dish)

    restaurant = db.get(Restaurant, dish.restaurant_id)

    if not restaurant or not restaurant.is_open:
        raise HTTPException(
            400,
            "Restaurant is currently closed",
        )

    cart = get_user_cart(db, user.id)

    existing_items = db.scalars(
        select(CartItem).where(CartItem.cart_id == cart.id)
    ).all()

    # A cart can contain dishes from only one restaurant.
    for item in existing_items:
        existing_dish = db.get(Dish, item.dish_id)

        if (
            existing_dish
            and existing_dish.restaurant_id != dish.restaurant_id
        ):
            raise HTTPException(
                400,
                "Your cart contains items from another restaurant. "
                "Clear it first.",
            )

    item = db.scalar(
        select(CartItem).where(
            CartItem.cart_id == cart.id,
            CartItem.dish_id == dish_id,
        )
    )

    if item:
        if item.quantity + quantity > 20:
            raise HTTPException(
                400,
                "Maximum quantity per dish is 20",
            )

        # Additive behaviour: increase existing quantity.
        item.quantity += quantity

    else:
        db.add(
            CartItem(
                cart_id=cart.id,
                dish_id=dish_id,
                quantity=quantity,
            )
        )

    db.commit()

    return view_cart(db, user)


# ============================================================
# SET EXACT CART QUANTITY
# ============================================================

def set_cart_quantity(
    db: Session,
    user: User,
    dish_id: str,
    quantity: int,
):
    """
    Replace the existing quantity with an exact quantity.

    Example:
        Existing quantity = 4
        Requested quantity = 1
        New quantity = 1
    """

    if quantity < 1 or quantity > 20:
        raise HTTPException(
            400,
            "Quantity must be between 1 and 20",
        )

    dish = db.get(Dish, dish_id)

    if not dish:
        raise HTTPException(404, "Dish not found")

    check_dish_eligibility(user, dish)

    restaurant = db.get(Restaurant, dish.restaurant_id)

    if not restaurant or not restaurant.is_open:
        raise HTTPException(
            400,
            "Restaurant is currently closed",
        )

    cart = get_user_cart(db, user.id)

    item = db.scalar(
        select(CartItem).where(
            CartItem.cart_id == cart.id,
            CartItem.dish_id == dish_id,
        )
    )

    if not item:
        raise HTTPException(
            404,
            "Dish is not in your cart",
        )

    item.quantity = quantity

    db.commit()

    return view_cart(db, user)


# ============================================================
# REMOVE SPECIFIC QUANTITY FROM CART
# ============================================================

def remove_from_cart(
    db: Session,
    user: User,
    dish_id: str,
    quantity: int = 1,
):
    """
    Remove a specified number of units from a cart item.

    Example:
        Existing quantity = 5
        Remove quantity = 2
        Remaining quantity = 3

    If the requested quantity equals the existing quantity,
    the entire dish is removed.
    """

    if quantity < 1:
        raise HTTPException(
            400,
            "Removal quantity must be at least 1",
        )

    cart = get_user_cart(db, user.id)

    item = db.scalar(
        select(CartItem).where(
            CartItem.cart_id == cart.id,
            CartItem.dish_id == dish_id,
        )
    )

    if not item:
        raise HTTPException(
            404,
            "Dish is not in your cart",
        )

    if quantity > item.quantity:
        raise HTTPException(
            400,
            f"Cannot remove {quantity}. "
            f"Only {item.quantity} unit(s) are in your cart.",
        )

    if quantity == item.quantity:
        db.delete(item)
    else:
        item.quantity -= quantity

    db.commit()

    return view_cart(db, user)


# ============================================================
# CLEAR ENTIRE CART
# ============================================================

def clear_cart(
    db: Session,
    user: User,
):
    """Remove all items from the authenticated user's cart."""

    cart = get_user_cart(db, user.id)

    db.execute(
        delete(CartItem).where(
            CartItem.cart_id == cart.id
        )
    )

    db.commit()

    return view_cart(db, user)


# ============================================================
# VIEW CART
# ============================================================

def view_cart(db: Session, user: User):
    cart = get_user_cart(db, user.id)

    items = db.scalars(
        select(CartItem).where(CartItem.cart_id == cart.id)
    ).all()

    result = []
    total = 0

    for item in items:
        dish = db.get(Dish, item.dish_id)

        if not dish:
            continue

        line_total = dish.price * item.quantity
        total += line_total

        result.append({
            "dish_id": dish.id,
            "name": dish.name,
            "quantity": item.quantity,
            "unit_price": dish.price,
            "line_total": line_total,
        })

    return {
        "cart_id": cart.id,
        "items": result,
        "total": total,
        "budget": user.budget,
        "within_budget": total <= user.budget,
    }


# ============================================================
# ORDER PREVIEW
# ============================================================

def preview_order(
    db: Session,
    user: User,
    delivery_address: str,
):
    delivery_address = delivery_address.strip()
    if not 5 <= len(delivery_address) <= 500:
        raise HTTPException(400, "Delivery address must be between 5 and 500 characters")
    cart_data = view_cart(db, user)

    if not cart_data["items"]:
        raise HTTPException(400, "Your cart is empty")

    cart = get_user_cart(db, user.id)

    cart_items = db.scalars(
        select(CartItem).where(CartItem.cart_id == cart.id)
    ).all()

    snapshot = []

    for item in cart_items:
        dish = db.get(Dish, item.dish_id)

        if not dish:
            raise HTTPException(
                400,
                "A cart item is unavailable",
            )

        check_dish_eligibility(user, dish)

        restaurant = db.get(Restaurant, dish.restaurant_id)

        if not restaurant or not restaurant.is_open:
            raise HTTPException(
                400,
                "A restaurant in your cart is closed",
            )

        snapshot.append({
            "dish_id": dish.id,
            "quantity": item.quantity,
            "unit_price": dish.price,
        })

    confirmation = OrderConfirmation(
        user_id=user.id,
        cart_id=cart.id,
        delivery_address=delivery_address,
        cart_snapshot=snapshot,
        expires_at=datetime.now(timezone.utc) + timedelta(minutes=10),
    )

    db.add(confirmation)
    db.commit()
    db.refresh(confirmation)

    return {
        "confirmation_id": confirmation.id,
        "expires_at": confirmation.expires_at,
        "delivery_address": delivery_address,
        "items": cart_data["items"],
        "total": cart_data["total"],
        "within_budget": cart_data["within_budget"],
        "requires_explicit_confirmation": True,
        "additional_confirmation_required": cart_data["total"] > 2000,
        "message": "Review this order. Nothing has been placed yet.",
    }


# ============================================================
# PLACE ORDER
# ============================================================

def place_order(
    db: Session,
    user: User,
    confirmation_id: str,
):
    # Lock the cart first in every mutation/placement path to serialize checkout.
    cart = get_user_cart(db, user.id)
    confirmation = db.scalar(
        select(OrderConfirmation).where(
            OrderConfirmation.id == confirmation_id,
            OrderConfirmation.user_id == user.id,
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )

    if not confirmation:
        raise HTTPException(
            404,
            "Invalid confirmation ID",
        )

    now = datetime.now(timezone.utc)

    if confirmation.consumed_at:
        raise HTTPException(
            400,
            "Confirmation has already been used",
        )

    expires_at = confirmation.expires_at

    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)

    if expires_at < now:
        raise HTTPException(
            400,
            "Confirmation expired. Preview your order again.",
        )

    if cart.id != confirmation.cart_id:
        raise HTTPException(
            400,
            "Cart changed. Preview your order again.",
        )

    cart_items = db.scalars(
        select(CartItem).where(CartItem.cart_id == cart.id)
    ).all()

    current_snapshot = []
    total = 0

    for item in cart_items:
        dish = db.get(Dish, item.dish_id)

        if not dish:
            raise HTTPException(
                400,
                "A cart item is unavailable",
            )

        check_dish_eligibility(user, dish)

        restaurant = db.get(Restaurant, dish.restaurant_id)

        if not restaurant or not restaurant.is_open:
            raise HTTPException(
                400,
                "A restaurant in your cart is closed",
            )

        current_snapshot.append({
            "dish_id": dish.id,
            "quantity": item.quantity,
            "unit_price": dish.price,
        })

        total += dish.price * item.quantity

    if not cart_items:
        raise HTTPException(400, "Your cart is empty")

    sort_snapshot = lambda items: sorted(
        items,
        key=lambda item: item["dish_id"],
    )

    if sort_snapshot(current_snapshot) != sort_snapshot(
        confirmation.cart_snapshot
    ):
        raise HTTPException(
            400,
            "Cart changed. Preview the order again.",
        )

    if total > 2000 and not confirmation.high_value_approved:
        # The first approval consumes the original capability. A separate call
        # must supply the fresh capability returned with the high-value warning.
        next_confirmation = OrderConfirmation(
            user_id=user.id,
            cart_id=cart.id,
            delivery_address=confirmation.delivery_address,
            cart_snapshot=current_snapshot,
            expires_at=confirmation.expires_at,
            high_value_approved=True,
        )
        confirmation.consumed_at = now
        db.add(next_confirmation)
        db.commit()
        db.refresh(next_confirmation)
        return {
            "confirmation_id": next_confirmation.id,
            "expires_at": next_confirmation.expires_at,
            "additional_confirmation_required": True,
            "total": total,
            "delivery_address": next_confirmation.delivery_address,
            "message": "This order exceeds ₹2,000. Ask the user again, then call place_order with this new confirmation ID. Nothing has been placed.",
        }

    order = Order(
        user_id=user.id,
        status="placed",
        delivery_address=confirmation.delivery_address,
        total_amount=total,
    )

    db.add(order)
    db.flush()

    for item in cart_items:
        dish = db.get(Dish, item.dish_id)

        db.add(
            OrderItem(
                order_id=order.id,
                dish_id=dish.id,
                dish_name=dish.name,
                quantity=item.quantity,
                unit_price=dish.price,
            )
        )

        db.delete(item)

    confirmation.consumed_at = now

    db.commit()
    db.refresh(order)

    return {
        "order_id": order.id,
        "status": order.status,
        "total": order.total_amount,
        "delivery_address": order.delivery_address,
        "message": "Order placed successfully",
    }


# ============================================================
# TRACK ORDER
# ============================================================

def track_order(
    db: Session,
    user: User,
    order_id: str,
):
    order = db.scalar(
        select(Order).where(
            Order.id == order_id,
            Order.user_id == user.id,
        ).with_for_update().execution_options(populate_existing=True)
    )

    if not order:
        raise HTTPException(404, "Order not found")

    if advance_order(order):
        db.commit()

    return {
        "order_id": order.id,
        "status": order.status,
        "total": order.total_amount,
        "delivery_address": order.delivery_address,
        "created_at": order.created_at,
    }


# ============================================================
# CANCEL ORDER
# ============================================================

def cancel_order(
    db: Session,
    user: User,
    order_id: str,
):
    order = db.scalar(
        select(Order).where(
            Order.id == order_id,
            Order.user_id == user.id,
        ).with_for_update().execution_options(populate_existing=True)
    )

    if not order:
        raise HTTPException(404, "Order not found")

    if advance_order(order):
        db.commit()

    if order.status not in ("placed", "accepted"):
        raise HTTPException(
            400,
            "This order can no longer be cancelled",
        )

    order.status = "cancelled"
    db.commit()

    return {
        "order_id": order.id,
        "status": order.status,
    }
