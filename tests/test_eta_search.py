import unittest

from app.models import User
from app.core.database import SessionLocal
from app.services import commerce


class EtaSearchTests(unittest.TestCase):
    def test_eta_uses_prep_plus_distance_based_travel(self):
        eta = commerce.estimate_delivery_eta(13.0, 77.0, 10, 13.0, 77.0)
        self.assertEqual(eta["prep_minutes"], 10)
        self.assertEqual(eta["travel_minutes"], 5)
        self.assertEqual(eta["eta_minutes"], 15)
        farther = commerce.estimate_delivery_eta(13.0, 77.0, 10, 13.1, 77.1)
        self.assertGreater(farther["travel_minutes"], eta["travel_minutes"])

    def test_search_price_and_rating_match_eligible_menu_items(self):
        user = User(id="eta-read-only", diet="veg", city="Bengaluru", allergens=["peanut"], budget=300)
        with SessionLocal() as db:
            restaurants = commerce.search_restaurants(db, user.city, user=user, max_price=300, min_rating=4)
            self.assertTrue(restaurants)
            for restaurant in restaurants:
                self.assertGreaterEqual(restaurant.rating, 4)
                eligible = [d for d in restaurant.dishes if d.veg_type == "veg" and "peanut" not in d.allergens and d.price <= 300]
                self.assertTrue(eligible)


if __name__ == "__main__":
    unittest.main()
