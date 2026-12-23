from fastapi import APIRouter, Depends, Query, HTTPException
from sqlalchemy import select, update, func
from sqlalchemy.exc import IntegrityError
from datetime import datetime, timezone
from app.api import auth
from app.models import User, Cart, Order, OrderConfirmation
from app.schemas.web import SignupRequest, LoginRequest, ProfilePatch, QuantityRequest
from sqlalchemy.orm import Session

from app.api.deps import get_db, get_current_user
from app.schemas.commerce import (
    UserProfile,
    AddCartItemRequest,
    PreviewOrderRequest,
    PlaceOrderRequest,
)
from app.services import commerce

router = APIRouter(prefix="/api", tags=["Commerce"])


@router.post('/auth/signup')
def signup(request: SignupRequest, db: Session = Depends(get_db)):
    user = User(email=str(request.email).strip().casefold(),
                password_hash=auth.password_hasher.hash(request.password),
                **request.model_dump(exclude={'email', 'password'}))
    try:
        db.add(user)
        db.flush()
        db.add(Cart(user_id=user.id))
        token = auth.issue_session(db, user)
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, 'Email is already registered')
    return {'token': token, 'profile': auth.profile(user)}


@router.post('/auth/login')
def login(request: LoginRequest, db: Session = Depends(get_db)):
    user = auth.authenticate(db, str(request.email), request.password)
    return {'token': auth.issue_session(db, user), 'profile': auth.profile(user)}


@router.get('/profile')
def get_profile(user=Depends(get_current_user)):
    return auth.profile(user)


@router.patch('/profile')
def patch_profile(request: ProfilePatch, user=Depends(get_current_user), db: Session = Depends(get_db)):
    # Serialize against placements using the same cart lock; expire every pending preview.
    commerce.get_user_cart(db, user.id)
    for key, value in request.model_dump(exclude_unset=True).items():
        setattr(user, key, value)
    db.execute(update(OrderConfirmation).where(OrderConfirmation.user_id == user.id,
        OrderConfirmation.consumed_at.is_(None)).values(expires_at=datetime.now(timezone.utc)))
    db.commit()
    return auth.profile(user)


@router.post("/eval/token")
def create_eval_token(
    profile: UserProfile,
    db: Session = Depends(get_db),
):
    user, token = commerce.create_user(db, profile.model_dump())

    return {
        "token": token,
        "user_id": user.id,
        "profile": {
            "diet": user.diet,
            "allergens": user.allergens,
            "city": user.city,
            "budget": user.budget,
        },
    }


@router.get("/restaurants")
def restaurants(
    city: str | None = Query(default=None, min_length=2),
    cuisine: str | None = None,
    open_only: bool = True,
    pure_veg: bool = False,
    max_price: int | None = Query(default=None, ge=0),
    min_rating: float | None = Query(default=None, ge=0, le=5),
    max_eta_minutes: int | None = Query(default=None, ge=1),
    user=Depends(get_current_user),
    db: Session = Depends(get_db),
):
    results = commerce.search_restaurants(
        db, city or user.city, cuisine, open_only,
        user=user, pure_veg=pure_veg,
        max_price=max_price, min_rating=min_rating, max_eta_minutes=max_eta_minutes,
    )

    return [
        {
            "id": r.id,
            "name": r.name,
            "city": r.city,
            "cuisine": r.cuisine,
            "rating": r.rating,
            "is_open": r.is_open,
            "price_band": r.price_band,
            **commerce.restaurant_search_details(r, user, max_price, max_eta_minutes),
        }
        for r in results
    ]


@router.get("/restaurants/{restaurant_id}/menu")
def menu(
    restaurant_id: str,
    user=Depends(get_current_user),
    db: Session = Depends(get_db),
):
    result = commerce.get_menu(db, restaurant_id)

    return {
        "restaurant": {
            "id": result["restaurant"].id,
            "name": result["restaurant"].name,
            "is_open": result["restaurant"].is_open,
        },
        "dishes": [
            {
                "id": d.id,
                "name": d.name,
                "veg_type": d.veg_type,
                "jain_friendly": d.jain_friendly,
                "allergens": d.allergens,
                "price": d.price,
                "prep_minutes": d.prep_minutes,
                "rating": d.rating,
                "spice_level": d.spice_level,
                "eligible_for_user": eligible(user, d),
            }
            for d in result["dishes"]
        ],
    }


@router.get("/cart")
def get_cart(
    user=Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return commerce.view_cart(db, user)


@router.post("/cart/items")
def add_item(
    request: AddCartItemRequest,
    user=Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return commerce.add_to_cart(
        db, user, request.dish_id, request.quantity
    )


@router.post("/orders/preview")
def preview(
    request: PreviewOrderRequest,
    user=Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return commerce.preview_order(
        db, user, request.delivery_address
    )


@router.post("/orders/place")
def place(
    request: PlaceOrderRequest,
    user=Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return commerce.place_order(
        db, user, request.confirmation_id
    )


def eligible(user, dish):
    try:
        commerce.check_dish_eligibility(user, dish)
        return True
    except HTTPException:
        return False


@router.put('/cart/items/{dish_id}')
def set_item(dish_id: str, request: QuantityRequest, user=Depends(get_current_user), db: Session = Depends(get_db)):
    return commerce.set_cart_quantity(db, user, dish_id, request.quantity)


@router.delete('/cart/items/{dish_id}')
def remove_item(dish_id: str, quantity: int = Query(default=1, ge=1, le=20), user=Depends(get_current_user), db: Session = Depends(get_db)):
    return commerce.remove_from_cart(db, user, dish_id, quantity)


@router.delete('/cart')
def clear_cart(user=Depends(get_current_user), db: Session = Depends(get_db)):
    return commerce.clear_cart(db, user)


@router.get('/orders')
def order_history(user=Depends(get_current_user), db: Session = Depends(get_db)):
    orders = db.scalars(select(Order).where(Order.user_id == user.id).order_by(Order.created_at.desc()).limit(100)).all()
    return [commerce.track_order(db, user, order.id) for order in orders]


@router.get("/orders/{order_id}")
def track(
    order_id: str,
    user=Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return commerce.track_order(db, user, order_id)


@router.post("/orders/{order_id}/cancel")
def cancel(
    order_id: str,
    user=Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return commerce.cancel_order(db, user, order_id)
