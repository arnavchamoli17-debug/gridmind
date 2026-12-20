"""CLI script to initialize SQLite and seed Dehradun weather & 2-year consumption data."""

from app.database import SessionLocal, init_db
from app.services.data_generator import seed_city_data


def main() -> None:
    init_db()
    with SessionLocal() as db:
        result = seed_city_data(db, city_name="Dehradun", force=True)
        print(result)


if __name__ == "__main__":
    main()
