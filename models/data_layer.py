"""SQLAlchemy ORM models for the GRIDMIND urban energy data layer."""

from datetime import datetime, timezone
from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class City(Base):
    """Represents a monitored city in the digital twin."""

    __tablename__ = "cities"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(120), unique=True, nullable=False)
    lat: Mapped[float] = mapped_column(Float, nullable=False)
    lng: Mapped[float] = mapped_column(Float, nullable=False)
    timezone_name: Mapped[str] = mapped_column(String(64), nullable=False, default="Asia/Kolkata")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    zones: Mapped[list["GridZone"]] = relationship(
        back_populates="city", cascade="all, delete-orphan"
    )
    weather_records: Mapped[list["WeatherTimeSeries"]] = relationship(
        back_populates="city", cascade="all, delete-orphan"
    )


class GridZone(Base):
    """Urban district / electricity load zone within a city."""

    __tablename__ = "grid_zones"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    city_id: Mapped[int] = mapped_column(ForeignKey("cities.id", ondelete="CASCADE"), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    zone_type: Mapped[str] = mapped_column(String(32), nullable=False)  # residential | commercial | industrial
    lat: Mapped[float] = mapped_column(Float, nullable=False)
    lng: Mapped[float] = mapped_column(Float, nullable=False)
    radius_km: Mapped[float] = mapped_column(Float, nullable=False, default=1.5)
    polygon_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    population: Mapped[int] = mapped_column(Integer, nullable=False, default=50000)
    base_load_mw: Mapped[float] = mapped_column(Float, nullable=False)
    grid_capacity_mw: Mapped[float] = mapped_column(Float, nullable=False, default=45.0)
    solar_capacity_mw: Mapped[float] = mapped_column(Float, nullable=False, default=8.0)
    wind_capacity_mw: Mapped[float] = mapped_column(Float, nullable=False, default=2.0)
    ac_sensitivity: Mapped[float] = mapped_column(Float, nullable=False, default=0.04)
    heating_sensitivity: Mapped[float] = mapped_column(Float, nullable=False, default=0.025)

    city: Mapped["City"] = relationship(back_populates="zones")
    consumption_records: Mapped[list["ConsumptionTimeSeries"]] = relationship(
        back_populates="zone", cascade="all, delete-orphan"
    )

    __table_args__ = (
        UniqueConstraint("city_id", "name", name="uq_city_zone_name"),
        Index("ix_grid_zones_city_type", "city_id", "zone_type"),
    )


class WeatherTimeSeries(Base):
    """Hourly historical and forecast weather observations from Open-Meteo."""

    __tablename__ = "weather_timeseries"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    city_id: Mapped[int] = mapped_column(ForeignKey("cities.id", ondelete="CASCADE"), nullable=False)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=False), nullable=False)
    is_forecast: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    temperature_c: Mapped[float] = mapped_column(Float, nullable=False)
    humidity_pct: Mapped[float] = mapped_column(Float, nullable=False, default=60.0)
    solar_radiation_wm2: Mapped[float] = mapped_column(Float, nullable=False)
    wind_speed_ms: Mapped[float] = mapped_column(Float, nullable=False)
    source: Mapped[str] = mapped_column(String(32), nullable=False, default="open-meteo")

    city: Mapped["City"] = relationship(back_populates="weather_records")

    __table_args__ = (
        UniqueConstraint("city_id", "timestamp", "is_forecast", name="uq_weather_city_ts_flag"),
        Index("ix_weather_city_ts", "city_id", "timestamp"),
    )


class ConsumptionTimeSeries(Base):
    """Hourly electricity consumption per zone (historical synthetic)."""

    __tablename__ = "consumption_timeseries"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    zone_id: Mapped[int] = mapped_column(ForeignKey("grid_zones.id", ondelete="CASCADE"), nullable=False)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=False), nullable=False)
    load_mw: Mapped[float] = mapped_column(Float, nullable=False)
    base_component_mw: Mapped[float] = mapped_column(Float, nullable=False)
    ac_component_mw: Mapped[float] = mapped_column(Float, nullable=False)
    heating_component_mw: Mapped[float] = mapped_column(Float, nullable=False)
    temperature_c: Mapped[float] = mapped_column(Float, nullable=False)

    zone: Mapped["GridZone"] = relationship(back_populates="consumption_records")

    __table_args__ = (
        UniqueConstraint("zone_id", "timestamp", name="uq_consumption_zone_ts"),
        Index("ix_consumption_zone_ts", "zone_id", "timestamp"),
    )
