"""Accelerated demo order lifecycle, verified with the actual database."""
from datetime import datetime, timedelta, timezone
import unittest

from fastapi import HTTPException

from app.models import Order, OrderItem
from app.services import commerce
import test_order_safety


class LifecycleTests(unittest.TestCase):
    setUp = test_order_safety.OrderSafetyTests.setUp
    cleanup = test_order_safety.OrderSafetyTests.cleanup
    preview = test_order_safety.OrderSafetyTests.preview

    def order_at_age(self, seconds):
        preview = self.preview()
        placed = commerce.place_order(self.db, self.user, preview["confirmation_id"])
        order = self.db.get(Order, placed["order_id"])
        order.created_at = datetime.now(timezone.utc) - timedelta(seconds=seconds)
        self.db.commit()
        return order

    def test_tracking_advances_and_persists_all_required_stages(self):
        order = self.order_at_age(0)
        original_time = datetime.now(timezone.utc)
        for seconds, status in ((0, "placed"), (16, "accepted"), (31, "preparing"), (46, "out_for_delivery"), (61, "delivered")):
            order.created_at = original_time - timedelta(seconds=seconds)
            self.db.commit()
            tracked = commerce.track_order(self.db, self.user, order.id)
            self.assertEqual(tracked["status"], status)
            self.db.expire(order)
            self.assertEqual(order.status, status)

    def test_preparing_cannot_be_cancelled(self):
        order = self.order_at_age(31)
        with self.assertRaisesRegex(HTTPException, "no longer"):
            commerce.cancel_order(self.db, self.user, order.id)

    def test_cancelled_order_never_advances(self):
        order = self.order_at_age(0)
        commerce.cancel_order(self.db, self.user, order.id)
        order.created_at = datetime.now(timezone.utc) - timedelta(seconds=90)
        self.db.commit()
        self.assertEqual(commerce.track_order(self.db, self.user, order.id)["status"], "cancelled")

    def test_order_history_snapshot_survives_new_cart(self):
        from sqlalchemy import select
        order = self.order_at_age(0)
        commerce.add_to_cart(self.db, self.user, "D0001", 3)
        commerce.clear_cart(self.db, self.user)
        purchased = self.db.scalar(select(OrderItem).where(OrderItem.order_id == order.id))
        self.assertEqual(purchased.quantity, 1)
        self.assertEqual(purchased.unit_price, 343)


if __name__ == "__main__":
    unittest.main()
