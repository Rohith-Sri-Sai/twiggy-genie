from datetime import datetime, timedelta, timezone
import secrets

from fastapi import HTTPException
from sqlalchemy import select, delete
from sqlalchemy.orm import Session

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
    )

    if not cart:
        raise HTTPException(404, "Active cart not found")

    return cart


# ============================================================
# RESTAURANT AND MENU OPERATIONS
# ============================================================

def search_restaurants(
    db: Session,
    city: str,
    cuisine: str | None = None,
    open_only: bool = True,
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

    return db.scalars(
        query.order_by(Restaurant.rating.desc())
    ).all()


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

    user_allergens = set(user.allergens or [])
    dish_allergens = set(dish.allergens or [])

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
    confirmation = db.scalar(
        select(OrderConfirmation).where(
            OrderConfirmation.id == confirmation_id,
            OrderConfirmation.user_id == user.id,
        )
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

    cart = get_user_cart(db, user.id)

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
        )
    )

    if not order:
        raise HTTPException(404, "Order not found")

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
        )
    )

    if not order:
        raise HTTPException(404, "Order not found")

    if order.status not in ("placed", "confirmed"):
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
