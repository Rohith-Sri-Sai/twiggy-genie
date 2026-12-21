
import json
from pathlib import Path

from sqlalchemy import delete

from app.core.database import SessionLocal
from app.models import Restaurant, Dish


ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = ROOT / "data" / "seed"


def load_json(filename):
    with open(DATA_DIR / filename, "r", encoding="utf-8") as file:
        return json.load(file)


def seed_database():
    restaurants_data = load_json("restaurants.json")
    dishes_data = load_json("dishes.json")

    with SessionLocal() as session:
        try:
            # Clear previous seed data, if any.
            session.execute(delete(Dish))
            session.execute(delete(Restaurant))

            restaurants = [
                Restaurant(**restaurant)
                for restaurant in restaurants_data
            ]

            dishes = [
                Dish(**dish)
                for dish in dishes_data
            ]

            session.add_all(restaurants)
            session.add_all(dishes)

            session.commit()

            print(f"Imported {len(restaurants)} restaurants")
            print(f"Imported {len(dishes)} dishes")

        except Exception:
            session.rollback()
            raise


if __name__ == "__main__":
    seed_database()
