"""REST API endpoints for the GRIDMIND urban energy data layer."""

from __future__ import annotations

import json
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models.data_layer import (
    City,
    ConsumptionTimeSeries,
    GridZone,
    WeatherTimeSeries,
)
from app.schemas.data_layer import (
    CityOut,
    ConsumptionPointOut,
    ConsumptionResponse,
    ConsumptionSummaryResponse,
    SeedResponse,
    WeatherPointOut,
    WeatherResponse,
    ZoneConsumptionSummary,
    ZoneCapacityUpdate,
    ZoneOut,
)
from app.services.data_generator import seed_city_data
from app.services.weather_service import fetch_open_meteo_weather, upsert_weather_points

router = APIRouter(prefix="/data", tags=["Data Layer"])


def _get_city_or_404(db: Session, city_name: str) -> City:
    city = db.scalar(select(City).where(func.lower(City.name) == city_name.lower()))
    if city is None:
        raise HTTPException(status_code=404, detail=f"City '{city_name}' not found. Run POST /api/v1/data/seed first.")
    return city


@router.get("/cities", response_model=list[CityOut])
def list_cities(db: Session = Depends(get_db)) -> list[CityOut]:
    """List all configured cities and their zone counts."""
    cities = db.scalars(select(City).order_by(City.name.asc())).all()
    results: list[CityOut] = []
    for c in cities:
        z_count = db.scalar(select(func.count(GridZone.id)).where(GridZone.city_id == c.id)) or 0
        results.append(
            CityOut(
                id=c.id,
                name=c.name,
                lat=c.lat,
                lng=c.lng,
                timezone_name=c.timezone_name,
                zone_count=z_count,
            )
        )
    return results


@router.get("/zones", response_model=list[ZoneOut])
def list_zones(
    city: str = Query(default=settings.default_city),
    zone_type: Literal["residential", "commercial", "industrial"] | None = Query(default=None),
    db: Session = Depends(get_db),
) -> list[ZoneOut]:
    """List city zones with lat/lng, polygon, metadata, and latest load."""
    city_obj = _get_city_or_404(db, city)
    stmt = select(GridZone).where(GridZone.city_id == city_obj.id)
    if zone_type:
        stmt = stmt.where(GridZone.zone_type == zone_type)
    zones = db.scalars(stmt.order_by(GridZone.id.asc())).all()

    out: list[ZoneOut] = []
    for z in zones:
        latest = db.execute(
            select(ConsumptionTimeSeries.load_mw, ConsumptionTimeSeries.timestamp)
            .where(ConsumptionTimeSeries.zone_id == z.id)
            .order_by(ConsumptionTimeSeries.timestamp.desc())
            .limit(1)
        ).first()
        out.append(
            ZoneOut(
                id=z.id,
                city_id=z.city_id,
                name=z.name,
                zone_type=z.zone_type,  # type: ignore[arg-type]
                lat=z.lat,
                lng=z.lng,
                radius_km=z.radius_km,
                polygon=json.loads(z.polygon_json or "[]"),
                population=z.population,
                base_load_mw=z.base_load_mw,
                grid_capacity_mw=z.grid_capacity_mw,
                solar_capacity_mw=z.solar_capacity_mw,
                wind_capacity_mw=z.wind_capacity_mw,
                ac_sensitivity=z.ac_sensitivity,
                heating_sensitivity=z.heating_sensitivity,
                latest_load_mw=latest[0] if latest else None,
                latest_timestamp=latest[1] if latest else None,
            )
        )
    return out


@router.patch("/zones/{zone_id}/capacities", response_model=ZoneOut)
def update_zone_capacities(
    zone_id: int,
    payload: ZoneCapacityUpdate,
    db: Session = Depends(get_db),
) -> ZoneOut:
    """Update installed solar and wind capacity (MW) for a grid zone."""
    zone = db.scalar(select(GridZone).where(GridZone.id == zone_id))
    if zone is None:
        raise HTTPException(status_code=404, detail=f"Zone {zone_id} not found.")

    zone.solar_capacity_mw = round(payload.solar_capacity_mw, 3)
    zone.wind_capacity_mw = round(payload.wind_capacity_mw, 3)
    db.commit()
    db.refresh(zone)

    latest = db.execute(
        select(ConsumptionTimeSeries.load_mw, ConsumptionTimeSeries.timestamp)
        .where(ConsumptionTimeSeries.zone_id == zone.id)
        .order_by(ConsumptionTimeSeries.timestamp.desc())
        .limit(1)
    ).first()

    return ZoneOut(
        id=zone.id,
        city_id=zone.city_id,
        name=zone.name,
        zone_type=zone.zone_type,  # type: ignore[arg-type]
        lat=zone.lat,
        lng=zone.lng,
        radius_km=zone.radius_km,
        polygon=json.loads(zone.polygon_json or "[]"),
        population=zone.population,
        base_load_mw=zone.base_load_mw,
        grid_capacity_mw=zone.grid_capacity_mw,
        solar_capacity_mw=zone.solar_capacity_mw,
        wind_capacity_mw=zone.wind_capacity_mw,
        ac_sensitivity=zone.ac_sensitivity,
        heating_sensitivity=zone.heating_sensitivity,
        latest_load_mw=latest[0] if latest else None,
        latest_timestamp=latest[1] if latest else None,
    )


@router.get("/weather", response_model=WeatherResponse)
def get_weather(
    city: str = Query(default=settings.default_city),
    start: datetime | None = Query(default=None),
    end: datetime | None = Query(default=None),
    include_forecast: bool = Query(default=True),
    only_forecast: bool = Query(default=False),
    limit: int = Query(default=500, ge=1, le=20000),
    db: Session = Depends(get_db),
) -> WeatherResponse:
    """Query historical and forecast weather data stored in SQLite."""
    city_obj = _get_city_or_404(db, city)
    stmt = select(WeatherTimeSeries).where(WeatherTimeSeries.city_id == city_obj.id)

    if only_forecast:
        stmt = stmt.where(WeatherTimeSeries.is_forecast.is_(True))
    elif not include_forecast:
        stmt = stmt.where(WeatherTimeSeries.is_forecast.is_(False))

    if start:
        stmt = stmt.where(WeatherTimeSeries.timestamp >= start)
    if end:
        stmt = stmt.where(WeatherTimeSeries.timestamp <= end)

    # Return most recent `limit` points when no explicit range is given, ordered chronologically
    rows = db.scalars(stmt.order_by(WeatherTimeSeries.timestamp.desc()).limit(limit)).all()
    rows = list(reversed(rows))

    return WeatherResponse(
        city=city_obj.name,
        count=len(rows),
        points=[WeatherPointOut.model_validate(r) for r in rows],
    )


@router.post("/weather/refresh")
def refresh_weather(
    city: str = Query(default=settings.default_city),
    db: Session = Depends(get_db),
) -> dict:
    """Fetch fresh historical + 7-day forecast weather from Open-Meteo and upsert into SQLite."""
    city_obj = _get_city_or_404(db, city)
    points, source = fetch_open_meteo_weather(
        lat=city_obj.lat,
        lng=city_obj.lng,
        timezone_name=city_obj.timezone_name,
    )
    count = upsert_weather_points(db, city_obj, points, replace_existing=False)
    return {"city": city_obj.name, "upserted": count, "source": source}


@router.get("/consumption", response_model=ConsumptionResponse)
def get_consumption(
    city: str = Query(default=settings.default_city),
    zone_id: int | None = Query(default=None),
    start: datetime | None = Query(default=None),
    end: datetime | None = Query(default=None),
    resolution: Literal["hourly", "daily"] = Query(default="hourly"),
    limit: int = Query(default=1000, ge=1, le=25000),
    db: Session = Depends(get_db),
) -> ConsumptionResponse:
    """Query synthetic hourly (or daily-aggregated) electricity consumption per zone."""
    city_obj = _get_city_or_404(db, city)
    zones = db.scalars(select(GridZone).where(GridZone.city_id == city_obj.id)).all()
    zone_map = {z.id: z.name for z in zones}

    if not zone_map:
        return ConsumptionResponse(city=city_obj.name, resolution=resolution, count=0, points=[])

    if zone_id is not None and zone_id not in zone_map:
        raise HTTPException(status_code=404, detail=f"Zone {zone_id} not found in {city_obj.name}.")

    target_zone_ids = [zone_id] if zone_id is not None else list(zone_map.keys())

    if resolution == "daily":
        day_expr = func.strftime("%Y-%m-%d 00:00:00", ConsumptionTimeSeries.timestamp)
        stmt = (
            select(
                day_expr.label("day"),
                ConsumptionTimeSeries.zone_id,
                func.avg(ConsumptionTimeSeries.load_mw).label("load_mw"),
                func.avg(ConsumptionTimeSeries.base_component_mw).label("base_mw"),
                func.avg(ConsumptionTimeSeries.ac_component_mw).label("ac_mw"),
                func.avg(ConsumptionTimeSeries.heating_component_mw).label("heating_mw"),
                func.avg(ConsumptionTimeSeries.temperature_c).label("temp_c"),
            )
            .where(ConsumptionTimeSeries.zone_id.in_(target_zone_ids))
        )
        if start:
            stmt = stmt.where(ConsumptionTimeSeries.timestamp >= start)
        if end:
            stmt = stmt.where(ConsumptionTimeSeries.timestamp <= end)
        stmt = stmt.group_by(day_expr, ConsumptionTimeSeries.zone_id).order_by(day_expr.desc()).limit(limit)
        rows = list(reversed(db.execute(stmt).all()))
        points = [
            ConsumptionPointOut(
                timestamp=datetime.fromisoformat(r.day),
                zone_id=r.zone_id,
                zone_name=zone_map.get(r.zone_id),
                load_mw=round(float(r.load_mw), 3),
                base_component_mw=round(float(r.base_mw), 3),
                ac_component_mw=round(float(r.ac_mw), 3),
                heating_component_mw=round(float(r.heating_mw), 3),
                temperature_c=round(float(r.temp_c), 2),
            )
            for r in rows
        ]
    else:
        stmt = select(ConsumptionTimeSeries).where(ConsumptionTimeSeries.zone_id.in_(target_zone_ids))
        if start:
            stmt = stmt.where(ConsumptionTimeSeries.timestamp >= start)
        if end:
            stmt = stmt.where(ConsumptionTimeSeries.timestamp <= end)
        rows = db.scalars(stmt.order_by(ConsumptionTimeSeries.timestamp.desc()).limit(limit)).all()
        rows = list(reversed(rows))
        points = [
            ConsumptionPointOut(
                timestamp=r.timestamp,
                zone_id=r.zone_id,
                zone_name=zone_map.get(r.zone_id),
                load_mw=r.load_mw,
                base_component_mw=r.base_component_mw,
                ac_component_mw=r.ac_component_mw,
                heating_component_mw=r.heating_component_mw,
                temperature_c=r.temperature_c,
            )
            for r in rows
        ]

    return ConsumptionResponse(
        city=city_obj.name,
        resolution=resolution,
        count=len(points),
        points=points,
    )


@router.get("/consumption/summary", response_model=ConsumptionSummaryResponse)
def get_consumption_summary(
    city: str = Query(default=settings.default_city),
    db: Session = Depends(get_db),
) -> ConsumptionSummaryResponse:
    """Return aggregated load statistics across all zones in the city."""
    city_obj = _get_city_or_404(db, city)
    zones = db.scalars(select(GridZone).where(GridZone.city_id == city_obj.id).order_by(GridZone.id.asc())).all()

    zone_summaries: list[ZoneConsumptionSummary] = []
    total_avg = 0.0
    total_peak = 0.0
    total_energy = 0.0

    for z in zones:
        agg = db.execute(
            select(
                func.count(ConsumptionTimeSeries.id),
                func.avg(ConsumptionTimeSeries.load_mw),
                func.min(ConsumptionTimeSeries.load_mw),
                func.max(ConsumptionTimeSeries.load_mw),
                func.sum(ConsumptionTimeSeries.load_mw),
                func.avg(ConsumptionTimeSeries.ac_component_mw),
                func.avg(ConsumptionTimeSeries.heating_component_mw),
            ).where(ConsumptionTimeSeries.zone_id == z.id)
        ).first()

        count = int(agg[0] or 0) if agg else 0
        avg_load = float(agg[1] or 0.0) if agg else 0.0
        min_load = float(agg[2] or 0.0) if agg else 0.0
        max_load = float(agg[3] or 0.0) if agg else 0.0
        sum_mwh = float(agg[4] or 0.0) if agg else 0.0
        avg_ac = float(agg[5] or 0.0) if agg else 0.0
        avg_heat = float(agg[6] or 0.0) if agg else 0.0

        peak_row = db.scalar(
            select(ConsumptionTimeSeries.timestamp)
            .where(ConsumptionTimeSeries.zone_id == z.id)
            .order_by(ConsumptionTimeSeries.load_mw.desc())
            .limit(1)
        )

        ac_share = (avg_ac / avg_load * 100.0) if avg_load > 0 else 0.0
        heat_share = (avg_heat / avg_load * 100.0) if avg_load > 0 else 0.0

        zone_summaries.append(
            ZoneConsumptionSummary(
                zone_id=z.id,
                zone_name=z.name,
                zone_type=z.zone_type,
                lat=z.lat,
                lng=z.lng,
                hours_count=count,
                avg_load_mw=round(avg_load, 2),
                min_load_mw=round(min_load, 2),
                max_load_mw=round(max_load, 2),
                total_energy_mwh=round(sum_mwh, 1),
                avg_ac_share_pct=round(ac_share, 2),
                avg_heating_share_pct=round(heat_share, 2),
                peak_timestamp=peak_row,
            )
        )
        total_avg += avg_load
        total_peak += max_load
        total_energy += sum_mwh

    return ConsumptionSummaryResponse(
        city=city_obj.name,
        total_avg_load_mw=round(total_avg, 2),
        total_peak_load_mw=round(total_peak, 2),
        total_energy_mwh=round(total_energy, 1),
        zones=zone_summaries,
    )


@router.post("/seed", response_model=SeedResponse)
def seed_data(
    city: str = Query(default=settings.default_city),
    force: bool = Query(default=False),
    db: Session = Depends(get_db),
) -> SeedResponse:
    """Seed city, 6 zones, 2 years of Open-Meteo weather + forecast, and synthetic consumption."""
    result = seed_city_data(db, city_name=city, force=force)
    return SeedResponse(**result)
