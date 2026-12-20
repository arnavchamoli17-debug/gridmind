"""SQLite database engine, session factory, and base model."""

from collections.abc import Generator
from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import settings


engine = create_engine(
    settings.database_url,
    connect_args={"check_same_thread": False},
    echo=False,
)


@event.listens_for(engine, "connect")
def _set_sqlite_pragma(dbapi_connection, _connection_record) -> None:
    """Enable WAL mode and foreign keys for better SQLite concurrency."""
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA journal_mode=WAL;")
    cursor.execute("PRAGMA foreign_keys=ON;")
    cursor.close()


SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


class Base(DeclarativeBase):
    """Declarative base for all ORM models."""


def get_db() -> Generator[Session, None, None]:
    """Yield a database session per FastAPI request."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db() -> None:
    """Create all database tables if they do not exist and apply lightweight column migrations."""
    from sqlalchemy import text
    from app.models import data_layer  # noqa: F401

    Base.metadata.create_all(bind=engine)
    with engine.begin() as conn:
        cols = {row[1] for row in conn.execute(text("PRAGMA table_info(weather_timeseries)"))}
        if "humidity_pct" not in cols:
            conn.execute(text("ALTER TABLE weather_timeseries ADD COLUMN humidity_pct FLOAT NOT NULL DEFAULT 60.0"))
        zone_cols = {row[1] for row in conn.execute(text("PRAGMA table_info(grid_zones)"))}
        if "grid_capacity_mw" not in zone_cols:
            conn.execute(text("ALTER TABLE grid_zones ADD COLUMN grid_capacity_mw FLOAT NOT NULL DEFAULT 45.0"))
        if "solar_capacity_mw" not in zone_cols:
            conn.execute(text("ALTER TABLE grid_zones ADD COLUMN solar_capacity_mw FLOAT NOT NULL DEFAULT 8.0"))
        if "wind_capacity_mw" not in zone_cols:
            conn.execute(text("ALTER TABLE grid_zones ADD COLUMN wind_capacity_mw FLOAT NOT NULL DEFAULT 2.0"))
