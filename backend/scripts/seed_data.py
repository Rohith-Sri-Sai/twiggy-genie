import argparse
import json
from pathlib import Path

from sqlalchemy import delete, func, select

from app.core.database import SessionLocal
from app.models import Restaurant, Dish


ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = ROOT / "data" / "seed"


def load_json(filename):
    with open(DATA_DIR / filename, "r", encoding="utf-8") as file:
        return json.load(file)


def seed_database(replace_existing=True):
    restaurants_data = load_json("restaurants.json")
    dishes_data = load_json("dishes.json")

    with SessionLocal() as session:
        try:
            # Only the explicit legacy/manual seeder may replace catalogue data.
            if replace_existing:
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


def seed_if_empty():
    """Safe startup path: never delete an existing catalogue or its order links."""
    with SessionLocal() as session:
        restaurants = session.scalar(select(func.count()).select_from(Restaurant))
        dishes = session.scalar(select(func.count()).select_from(Dish))
    if restaurants and dishes:
        print(f'Existing catalogue preserved: {restaurants} restaurants / {dishes} dishes')
        return False
    if restaurants or dishes:
        raise RuntimeError('Partially populated catalogue; startup will not delete or overwrite it')
    seed_database(replace_existing=False)
    return True


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument('--if-empty', action='store_true', help='Never replace an existing catalogue')
    args = parser.parse_args()
    seed_if_empty() if args.if_empty else seed_database()
