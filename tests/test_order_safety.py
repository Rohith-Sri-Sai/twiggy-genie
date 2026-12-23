"""Order safety tests; all writes roll back, including service commits."""
from datetime import datetime, timedelta, timezone
import unittest

from fastapi import HTTPException
from sqlalchemy import select, func
from sqlalchemy.orm import Session

from app.core.database import engine
from app.models import Dish, Order, OrderConfirmation
from app.services import commerce


class OrderSafetyTests(unittest.TestCase):
    def setUp(self):
        self.connection = engine.connect()
        self.transaction = self.connection.begin()
        self.db = Session(bind=self.connection, join_transaction_mode="create_savepoint")
        self.addCleanup(self.cleanup)
        self.user, _ = commerce.create_user(self.db, {"diet": "veg", "allergens": [], "city": "Bengaluru", "budget": 500})

    def cleanup(self):
        self.db.close()
        self.transaction.rollback()
        self.connection.close()

    def preview(self, quantity=1):
        commerce.add_to_cart(self.db, self.user, "D0001", quantity)
        return commerce.preview_order(self.db, self.user, "RGIPT, Bengaluru")

    def test_high_value_order_requires_separate_rotated_confirmation(self):
        preview = self.preview(6)
        first = commerce.place_order(self.db, self.user, preview["confirmation_id"])
        self.assertNotIn("order_id", first)
        self.assertTrue(first["additional_confirmation_required"])
        self.assertNotEqual(first["confirmation_id"], preview["confirmation_id"])
        self.assertEqual(self.db.scalar(select(func.count()).select_from(Order).where(Order.user_id == self.user.id)), 0)
        with self.assertRaises(HTTPException):
            commerce.place_order(self.db, self.user, preview["confirmation_id"])
        placed = commerce.place_order(self.db, self.user, first["confirmation_id"])
        self.assertEqual(commerce.track_order(self.db, self.user, placed["order_id"])["total"], 2058)
        with self.assertRaises(HTTPException):
            commerce.place_order(self.db, self.user, first["confirmation_id"])

    def test_changed_cart_and_foreign_confirmation_rejected(self):
        preview = self.preview()
        foreign, _ = commerce.create_user(self.db, {"diet": "nonveg", "city": "Bengaluru"})
        with self.assertRaises(HTTPException):
            commerce.place_order(self.db, foreign, preview["confirmation_id"])
        commerce.set_cart_quantity(self.db, self.user, "D0001", 2)
        with self.assertRaisesRegex(HTTPException, "Cart changed"):
            commerce.place_order(self.db, self.user, preview["confirmation_id"])

    def test_expired_preview_rejected(self):
        preview = self.preview()
        confirmation = self.db.get(OrderConfirmation, preview["confirmation_id"])
        confirmation.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
        self.db.commit()
        with self.assertRaisesRegex(HTTPException, "expired"):
            commerce.place_order(self.db, self.user, confirmation.id)

    def test_allergen_case_and_plural_are_not_bypasses(self):
        self.user.allergens = [" PEANUTS "]
        dish = self.db.get(Dish, "D0015")
        with self.assertRaisesRegex(HTTPException, "allergen"):
            commerce.check_dish_eligibility(self.user, dish)

    def test_delivery_address_is_validated_in_shared_service(self):
        commerce.add_to_cart(self.db, self.user, "D0001", 1)
        with self.assertRaises(HTTPException):
            commerce.preview_order(self.db, self.user, "  ")


if __name__ == "__main__":
    unittest.main()
