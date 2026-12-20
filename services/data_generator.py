"""City zone definitions (default: Dehradun) and 2-year synthetic hourly load generator."""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from datetime import datetime
from typing import Sequence

import numpy as np
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.config import settings
from app.models.data_layer import (
    City,
    ConsumptionTimeSeries,
    GridZone,
    WeatherTimeSeries,
)
from app.services.weather_service import fetch_open_meteo_weather, upsert_weather_points


@dataclass(frozen=True)
class ZoneTemplate:
    name: str
    zone_type: str
    lat: float
    lng: float
    radius_km: float
    population: int
    base_load_mw: float
    grid_capacity_mw: float
    solar_capacity_mw: float
    wind_capacity_mw: float
    ac_sensitivity: float
    heating_sensitivity: float


DEHRADUN_ZONES: list[ZoneTemplate] = [
    ZoneTemplate(
        name="Rajpur Road",
        zone_type="residential",
        lat=30.3650,
        lng=78.0650,
        radius_km=2.0,
        population=115000,
        base_load_mw=28.0,
        grid_capacity_mw=36.0,
        solar_capacity_mw=9.5,
        wind_capacity_mw=2.5,
        ac_sensitivity=0.052,
        heating_sensitivity=0.038,
    ),
    ZoneTemplate(
        name="Vasant Vihar & Indira Nagar",
        zone_type="residential",
        lat=30.3150,
        lng=77.9980,
        radius_km=2.4,
        population=165000,
        base_load_mw=36.0,
        grid_capacity_mw=46.0,
        solar_capacity_mw=11.0,
        wind_capacity_mw=1.5,
        ac_sensitivity=0.050,
        heating_sensitivity=0.035,
    ),
    ZoneTemplate(
        name="Paltan Bazaar & Clock Tower",
        zone_type="commercial",
        lat=30.3243,
        lng=78.0419,
        radius_km=1.4,
        population=85000,
        base_load_mw=32.0,
        grid_capacity_mw=40.0,
        solar_capacity_mw=7.5,
        wind_capacity_mw=1.0,
        ac_sensitivity=0.062,
        heating_sensitivity=0.020,
    ),
    ZoneTemplate(
        name="IT Park (Sahastradhara Rd)",
        zone_type="commercial",
        lat=30.3540,
        lng=78.0810,
        radius_km=1.6,
        population=48000,
        base_load_mw=26.0,
        grid_capacity_mw=34.0,
        solar_capacity_mw=14.0,
        wind_capacity_mw=3.0,
        ac_sensitivity=0.068,
        heating_sensitivity=0.018,
    ),
    ZoneTemplate(
        name="Selaqui Industrial Area",
        zone_type="industrial",
        lat=30.3610,
        lng=77.8480,
        radius_km=2.8,
        population=42000,
        base_load_mw=54.0,
        grid_capacity_mw=64.0,
        solar_capacity_mw=18.0,
        wind_capacity_mw=6.0,
        ac_sensitivity=0.024,
        heating_sensitivity=0.010,
    ),
    ZoneTemplate(
        name="Patel Nagar & ISBT",
        zone_type="industrial",
        lat=30.2910,
        lng=78.0050,
        radius_km=2.1,
        population=95000,
        base_load_mw=38.0,
        grid_capacity_mw=46.0,
        solar_capacity_mw=12.0,
        wind_capacity_mw=3.5,
        ac_sensitivity=0.032,
        heating_sensitivity=0.015,
    ),
]


# Normalized 24-hour load shapes (index 0 = 00:00, index 23 = 23:00)
_DAILY_PROFILES: dict[str, list[float]] = {
    "residential": [
        0.62, 0.54, 0.49, 0.47, 0.50, 0.60, 0.78, 0.96, 1.02, 0.92, 0.84, 0.82,
        0.85, 0.84, 0.82, 0.85, 0.92, 1.05, 1.24, 1.36, 1.34, 1.20, 0.98, 0.76,
    ],
    "commercial": [
        0.42, 0.38, 0.36, 0.35, 0.37, 0.44, 0.58, 0.78, 1.02, 1.22, 1.32, 1.36,
        1.34, 1.35, 1.34, 1.30, 1.25, 1.18, 1.08, 0.96, 0.82, 0.66, 0.54, 0.46,
    ],
    "industrial": [
        0.82, 0.80, 0.79, 0.79, 0.81, 0.86, 0.94, 1.06, 1.16, 1.20, 1.22, 1.21,
        1.16, 1.18, 1.20, 1.19, 1.15, 1.08, 1.00, 0.95, 0.91, 0.88, 0.85, 0.83,
    ],
}

_WEEKLY_MULTIPLIERS: dict[str, dict[int, float]] = {
    # 0=Monday .. 6=Sunday
    "residential": {0: 0.98, 1: 0.98, 2: 0.99, 3: 0.99, 4: 1.00, 5: 1.07, 6: 1.10},
    "commercial": {0: 1.04, 1: 1.05, 2: 1.05, 3: 1.05, 4: 1.04, 5: 0.86, 6: 0.72},
    "industrial": {0: 1.06, 1: 1.07, 2: 1.07, 3: 1.06, 4: 1.04, 5: 0.88, 6: 0.68},
}


def _make_hex_polygon(lat: float, lng: float, radius_km: float) -> list[list[float]]:
    """Create a 6-vertex [lat, lng] polygon around a zone center for Leaflet."""
    d_lat = radius_km / 111.32
    d_lng = radius_km / (111.32 * math.cos(math.radians(lat)))
    vertices: list[list[float]] = []
    for k in range(6):
        angle = math.radians(60 * k + 15)
        vertices.append([round(lat + d_lat * math.sin(angle), 5), round(lng + d_lng * math.cos(angle), 5)])
    return vertices


def ensure_city_and_zones(db: Session, city_name: str = settings.default_city) -> tuple[City, list[GridZone], int]:
    """Ensure the default city and its 6 zones exist in SQLite."""
    city = db.scalar(select(City).where(City.name == city_name))
    if city is None:
        city = City(
            name=city_name,
            lat=settings.default_lat,
            lng=settings.default_lng,
            timezone_name=settings.default_timezone,
        )
        db.add(city)
        db.flush()

    existing_zones = {z.name: z for z in db.scalars(select(GridZone).where(GridZone.city_id == city.id)).all()}
    created = 0
    zones: list[GridZone] = []

    for tmpl in DEHRADUN_ZONES:
        if tmpl.name in existing_zones:
            zones.append(existing_zones[tmpl.name])
            continue
        poly = _make_hex_polygon(tmpl.lat, tmpl.lng, tmpl.radius_km)
        zone = GridZone(
            city_id=city.id,
            name=tmpl.name,
            zone_type=tmpl.zone_type,
            lat=tmpl.lat,
            lng=tmpl.lng,
            radius_km=tmpl.radius_km,
            polygon_json=json.dumps(poly),
            population=tmpl.population,
            base_load_mw=tmpl.base_load_mw,
            grid_capacity_mw=tmpl.grid_capacity_mw,
            solar_capacity_mw=tmpl.solar_capacity_mw,
            wind_capacity_mw=tmpl.wind_capacity_mw,
            ac_sensitivity=tmpl.ac_sensitivity,
            heating_sensitivity=tmpl.heating_sensitivity,
        )
        db.add(zone)
        zones.append(zone)
        created += 1

    db.commit()
    for z in zones:
        db.refresh(z)
    return city, zones, created


def generate_synthetic_consumption(
    db: Session,
    city: City,
    zones: Sequence[GridZone],
    replace_existing: bool = True,
) -> int:
    """
    Generate 2 years of realistic hourly electricity consumption per zone,
    aligned with historical weather observations in SQLite.
    """
    weather_rows = db.scalars(
        select(WeatherTimeSeries)
        .where(
            WeatherTimeSeries.city_id == city.id,
            WeatherTimeSeries.is_forecast.is_(False),
        )
        .order_by(WeatherTimeSeries.timestamp.asc())
    ).all()

    if not weather_rows:
        return 0

    if replace_existing:
        zone_ids = [z.id for z in zones]
        db.execute(delete(ConsumptionTimeSeries).where(ConsumptionTimeSeries.zone_id.in_(zone_ids)))
        db.commit()

    first_ts: datetime = weather_rows[0].timestamp
    rng = np.random.default_rng(2026)
    total_inserted = 0

    for zone in zones:
        daily_curve = _DAILY_PROFILES[zone.zone_type]
        weekly_map = _WEEKLY_MULTIPLIERS[zone.zone_type]
        ar_noise = 0.0
        zone_rows: list[dict] = []

        for w in weather_rows:
            ts = w.timestamp
            hour = ts.hour
            weekday = ts.weekday()
            day_of_year = ts.timetuple().tm_yday
            years_elapsed = max(0.0, (ts - first_ts).total_seconds() / (365.0 * 86400.0))

            # 1. Base load with daily, weekly, seasonal, and ~3% YoY growth
            seasonal_factor = 1.0 + 0.07 * math.sin(2 * math.pi * (day_of_year - 95) / 365.0)
            growth_factor = 1.0 + 0.03 * years_elapsed
            raw_base = (
                zone.base_load_mw
                * daily_curve[hour]
                * weekly_map[weekday]
                * seasonal_factor
                * growth_factor
            )

            # AR(1) autocorrelated noise (+/- ~3.5%)
            ar_noise = 0.72 * ar_noise + float(rng.normal(0.0, 0.025))
            base_mw = max(2.0, raw_base * (1.0 + ar_noise))

            # 2. Temperature-driven AC load (above 24 C, weighted by daytime/evening occupancy)
            temp = w.temperature_c
            occupancy_weight = 0.65 + 0.35 * min(1.3, daily_curve[hour])
            if temp > 24.0:
                cdh = temp - 24.0
                ac_mw = zone.base_load_mw * zone.ac_sensitivity * (cdh ** 1.25) * occupancy_weight
            else:
                ac_mw = 0.0

            # 3. Temperature-driven Heating load (below 14 C)
            if temp < 14.0:
                hdh = 14.0 - temp
                heating_mw = zone.base_load_mw * zone.heating_sensitivity * (hdh ** 1.15) * occupancy_weight
            else:
                heating_mw = 0.0

            total_mw = base_mw + ac_mw + heating_mw

            zone_rows.append(
                {
                    "zone_id": zone.id,
                    "timestamp": ts,
                    "load_mw": round(total_mw, 3),
                    "base_component_mw": round(base_mw, 3),
                    "ac_component_mw": round(ac_mw, 3),
                    "heating_component_mw": round(heating_mw, 3),
                    "temperature_c": round(temp, 2),
                }
            )

        # Bulk insert in batches using SQLAlchemy Core for speed
        batch_size = 5000
        for i in range(0, len(zone_rows), batch_size):
            db.execute(ConsumptionTimeSeries.__table__.insert(), zone_rows[i : i + batch_size])
        db.commit()
        total_inserted += len(zone_rows)

    return total_inserted


def seed_city_data(db: Session, city_name: str = settings.default_city, force: bool = False) -> dict:
    """Seed city, 6 zones, 2 years of Open-Meteo weather + forecast, and synthetic consumption."""
    city, zones, zones_created = ensure_city_and_zones(db, city_name=city_name)

    existing_weather = db.scalar(
        select(WeatherTimeSeries.id).where(WeatherTimeSeries.city_id == city.id).limit(1)
    )
    existing_consumption = db.scalar(
        select(ConsumptionTimeSeries.id)
        .where(ConsumptionTimeSeries.zone_id.in_([z.id for z in zones]))
        .limit(1)
    )

    if not force and existing_weather is not None and existing_consumption is not None:
        return {
            "city": city.name,
            "zones_created": zones_created,
            "weather_records": 0,
            "consumption_records": 0,
            "weather_source": "cached-sqlite",
            "message": "Database already seeded. Pass force=true to regenerate.",
        }

    weather_points, weather_source = fetch_open_meteo_weather(
        lat=city.lat,
        lng=city.lng,
        timezone_name=city.timezone_name,
    )
    weather_count = upsert_weather_points(db, city, weather_points, replace_existing=force)
    consumption_count = generate_synthetic_consumption(db, city, zones, replace_existing=True)

    return {
        "city": city.name,
        "zones_created": zones_created,
        "weather_records": weather_count,
        "consumption_records": consumption_count,
        "weather_source": weather_source,
        "message": f"Seeded {city.name} with {len(zones)} zones, {weather_count} weather rows, and {consumption_count} consumption rows.",
    }
