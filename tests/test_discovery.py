"""Focused discovery regression tests against the real seeded database.

Run from the repository root:
PYTHONPATH=backend .venv/Scripts/python.exe -m unittest discover -s tests -v
"""
import json
from pathlib import Path
import unittest

from app.core.database import SessionLocal
from app.models import User
from app.services import commerce


ROOT = Path(__file__).resolve().parents[1]


class DiscoveryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.restaurants = json.loads((ROOT / "data/seed/restaurants.json").read_text(encoding="utf-8"))
        cls.dishes = json.loads((ROOT / "data/seed/dishes.json").read_text(encoding="utf-8"))

    def setUp(self):
        self.db = SessionLocal()
        self.addCleanup(self.db.close)

    def expected_ids(self, diet, allergens=(), pure_veg=False):
        # The dataset calls milk allergens "dairy".
        allergens = {"dairy" if value == "milk" else value for value in allergens}
        expected = set()
        for restaurant in self.restaurants:
            if restaurant["city"] != "Bengaluru" or not restaurant["is_open"]:
                continue
            dishes = [d for d in self.dishes if d["restaurant_id"] == restaurant["id"]]
            if pure_veg and any(d["veg_type"] != "veg" for d in dishes):
                continue
            for dish in dishes:
                if diet in {"veg", "jain"} and dish["veg_type"] != "veg":
                    continue
                if diet == "jain" and not dish["jain_friendly"]:
                    continue
                if diet == "eggetarian" and dish["veg_type"] == "nonveg":
                    continue
                if set(allergens) & set(dish["allergens"]):
                    continue
                expected.add(restaurant["id"])
                break
        return expected

    def search(self, diet="veg", allergens=(), **kwargs):
        user = User(id="discovery-read-only", diet=diet, city="Bengaluru", allergens=list(allergens), budget=500)
        return commerce.search_restaurants(self.db, user.city, user=user, **kwargs)

    def test_ordinary_vegetarian_search_includes_mixed_menu_restaurants(self):
        actual = {r.id for r in self.search()}
        self.assertIn("R001", actual)
        self.assertEqual(actual, self.expected_ids("veg"))

    def test_pure_vegetarian_is_explicit_and_uses_entire_menu(self):
        self.assertEqual({r.id for r in self.search(pure_veg=True)}, self.expected_ids("veg", pure_veg=True))

    def test_jain_and_allergen_profiles_filter_dishes(self):
        for diet in ("jain", "eggetarian", "nonveg"):
            with self.subTest(diet=diet):
                allergens = ("peanut", "milk")
                self.assertEqual({r.id for r in self.search(diet, allergens)}, self.expected_ids(diet, allergens))

    def test_no_eligible_dishes_excludes_restaurant(self):
        # Isolate a read-only search scenario in a rolled-back transaction.
        from sqlalchemy import update
        from app.models import Dish
        self.db.execute(update(Dish).where(Dish.restaurant_id == "R001").values(veg_type="nonveg"))
        self.db.flush()
        self.assertNotIn("R001", {r.id for r in self.search()})
        self.db.rollback()

    def test_city_cuisine_and_closed_filters_are_preserved(self):
        results = self.search(cuisine="South Indian")
        self.assertTrue(results)
        self.assertTrue(all(r.city == "Bengaluru" and r.is_open and "South Indian" in r.cuisine for r in results))


if __name__ == "__main__":
    unittest.main()
