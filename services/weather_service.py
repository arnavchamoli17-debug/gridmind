"""Open-Meteo weather ingestion service (historical archive + 7-day forecast)."""

from __future__ import annotations

import logging
import math
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Iterable

import httpx
import numpy as np
from sqlalchemy import delete
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from app.config import settings
from app.models.data_layer import City, WeatherTimeSeries

logger = logging.getLogger(__name__)


@dataclass
class WeatherPoint:
    timestamp: datetime
    is_forecast: bool
    temperature_c: float
    humidity_pct: float
    solar_radiation_wm2: float
    wind_speed_ms: float
    source: str


def _parse_open_meteo_hourly(
    payload: dict, is_forecast: bool, source: str = "open-meteo"
) -> list[WeatherPoint]:
    """Parse Open-Meteo hourly JSON payload into WeatherPoint records."""
    hourly = payload.get("hourly", {})
    times = hourly.get("time", [])
    temps = hourly.get("temperature_2m", [])
    hums = hourly.get("relative_humidity_2m", [])
    rads = hourly.get("shortwave_radiation", [])
    winds = hourly.get("wind_speed_10m", [])

    points: list[WeatherPoint] = []
    for idx, ts_str in enumerate(times):
        temp = temps[idx] if idx < len(temps) and temps[idx] is not None else 22.0
        hum = hums[idx] if idx < len(hums) and hums[idx] is not None else 60.0
        rad = rads[idx] if idx < len(rads) and rads[idx] is not None else 0.0
        wind = winds[idx] if idx < len(winds) and winds[idx] is not None else 1.8
        points.append(
            WeatherPoint(
                timestamp=datetime.fromisoformat(ts_str),
                is_forecast=is_forecast,
                temperature_c=round(float(temp), 2),
                humidity_pct=round(min(100.0, max(5.0, float(hum))), 1),
                solar_radiation_wm2=round(max(0.0, float(rad)), 2),
                wind_speed_ms=round(max(0.0, float(wind)), 2),
                source=source,
            )
        )
    return points


def _generate_fallback_weather(
    start_dt: datetime, end_dt: datetime, is_forecast: bool, seed: int = 42
) -> list[WeatherPoint]:
    """Generate realistic Dehradun-like hourly weather if Open-Meteo is unavailable."""
    rng = np.random.default_rng(seed)
    points: list[WeatherPoint] = []
    current = start_dt.replace(minute=0, second=0, microsecond=0)
    total_hours = int((end_dt - current).total_seconds() // 3600) + 1

    temp_noise = 0.0
    wind_noise = 0.0
    for i in range(max(0, total_hours)):
        ts = current + timedelta(hours=i)
        day_of_year = ts.timetuple().tm_yday
        hour = ts.hour

        # Dehradun seasonal mean temperature: ~12C in Jan, ~30C in May/Jun, ~26C monsoon
        seasonal_mean = 21.5 - 8.5 * math.cos(2 * math.pi * (day_of_year - 15) / 365.0)
        if 150 <= day_of_year <= 255:  # Monsoon moderation
            seasonal_mean -= 2.2
        diurnal_amp = 5.5 if 170 <= day_of_year <= 260 else 7.0
        diurnal = -diurnal_amp * math.cos(2 * math.pi * (hour - 4) / 24.0)
        temp_noise = 0.85 * temp_noise + float(rng.normal(0, 0.7))
        temp = round(seasonal_mean + diurnal + temp_noise, 2)

        # Solar shortwave radiation (W/m2)
        if 6 <= hour <= 18:
            solar_elevation = math.sin(math.pi * (hour - 6) / 12.0)
            cloud_factor = 0.58 if 180 <= day_of_year <= 255 else 0.86
            rad = max(0.0, 880.0 * (solar_elevation ** 1.2) * cloud_factor * float(rng.uniform(0.82, 1.05)))
        else:
            rad = 0.0

        # Wind speed (m/s) - Dehradun valley winds are typically 1.2 - 4.5 m/s
        wind_noise = 0.75 * wind_noise + float(rng.normal(0, 0.5))
        wind = max(0.3, 2.1 + 0.9 * math.sin(2 * math.pi * (hour - 9) / 24.0) + wind_noise)

        # Relative humidity (%) - higher at night & during monsoon
        monsoon_hum = 22.0 if 175 <= day_of_year <= 255 else 0.0
        hum = min(98.0, max(18.0, 58.0 + monsoon_hum + 16.0 * math.cos(2 * math.pi * (hour - 4) / 24.0) + float(rng.normal(0, 4.0))))

        points.append(
            WeatherPoint(
                timestamp=ts,
                is_forecast=is_forecast,
                temperature_c=temp,
                humidity_pct=round(hum, 1),
                solar_radiation_wm2=round(rad, 2),
                wind_speed_ms=round(wind, 2),
                source="synthetic-fallback",
            )
        )
    return points


def fetch_open_meteo_weather(
    lat: float,
    lng: float,
    timezone_name: str = "Asia/Kolkata",
    history_days: int = settings.weather_history_days,
    forecast_days: int = settings.weather_forecast_days,
) -> tuple[list[WeatherPoint], str]:
    """
    Fetch 2 years of historical weather + 7-day forecast from Open-Meteo.
    Falls back gracefully to synthetic climatology if the API is unreachable or rejects dates.
    """
    now_local = datetime.now(timezone.utc).replace(tzinfo=None, minute=0, second=0, microsecond=0)
    forecast_points: list[WeatherPoint] = []
    history_points: list[WeatherPoint] = []
    sources_used: set[str] = set()

    with httpx.Client(timeout=settings.http_timeout_seconds) as client:
        # 1. Fetch forecast (+ past 5 days to bridge archive lag)
        try:
            resp = client.get(
                settings.open_meteo_forecast_url,
                params={
                    "latitude": lat,
                    "longitude": lng,
                    "hourly": "temperature_2m,relative_humidity_2m,shortwave_radiation,wind_speed_10m",
                    "wind_speed_unit": "ms",
                    "past_days": 5,
                    "forecast_days": forecast_days,
                    "timezone": timezone_name,
                },
            )
            resp.raise_for_status()
            payload = resp.json()
            parsed = _parse_open_meteo_hourly(payload, is_forecast=False, source="open-meteo-forecast")
            # Split into recent past vs future forecast relative to current hour
            cutoff = now_local + timedelta(hours=5, minutes=30) if timezone_name == "Asia/Kolkata" else now_local
            for pt in parsed:
                pt.is_forecast = pt.timestamp > cutoff
                forecast_points.append(pt)
            sources_used.add("open-meteo")
        except Exception as exc:
            logger.warning("Open-Meteo forecast fetch failed (%s); using fallback.", exc)

        # 2. Fetch historical archive (ending 5 days ago; Open-Meteo archive has ~2-5 day lag)
        archive_end: date = (now_local - timedelta(days=5)).date()
        archive_start: date = (now_local - timedelta(days=history_days)).date()
        try:
            resp = client.get(
                settings.open_meteo_archive_url,
                params={
                    "latitude": lat,
                    "longitude": lng,
                    "start_date": archive_start.isoformat(),
                    "end_date": archive_end.isoformat(),
                    "hourly": "temperature_2m,relative_humidity_2m,shortwave_radiation,wind_speed_10m",
                    "wind_speed_unit": "ms",
                    "timezone": timezone_name,
                },
            )
            resp.raise_for_status()
            payload = resp.json()
            history_points = _parse_open_meteo_hourly(
                payload, is_forecast=False, source="open-meteo-archive"
            )
            sources_used.add("open-meteo")
        except Exception as exc:
            logger.warning("Open-Meteo archive fetch failed (%s); using fallback.", exc)

    # Fill gaps or full fallback if API failed
    if not history_points:
        start_dt = now_local - timedelta(days=history_days)
        end_dt = now_local
        history_points = _generate_fallback_weather(start_dt, end_dt, is_forecast=False, seed=42)
        sources_used.add("synthetic-fallback")

    if not forecast_points:
        f_start = now_local + timedelta(hours=1)
        f_end = now_local + timedelta(days=forecast_days)
        forecast_points = _generate_fallback_weather(f_start, f_end, is_forecast=True, seed=99)
        sources_used.add("synthetic-fallback")

    # Deduplicate by (timestamp, is_forecast), preferring archive for historical and forecast for future
    merged: dict[tuple[datetime, bool], WeatherPoint] = {}
    for pt in history_points:
        merged[(pt.timestamp, pt.is_forecast)] = pt
    for pt in forecast_points:
        key = (pt.timestamp, pt.is_forecast)
        if key not in merged:
            merged[key] = pt

    combined = sorted(merged.values(), key=lambda p: (p.timestamp, p.is_forecast))
    source_label = "+".join(sorted(sources_used))
    return combined, source_label


def upsert_weather_points(
    db: Session, city: City, points: Iterable[WeatherPoint], replace_existing: bool = False
) -> int:
    """Persist weather points into SQLite using batched upserts."""
    points_list = list(points)
    if not points_list:
        return 0

    if replace_existing:
        db.execute(delete(WeatherTimeSeries).where(WeatherTimeSeries.city_id == city.id))
        db.commit()

    rows = [
        {
            "city_id": city.id,
            "timestamp": pt.timestamp,
            "is_forecast": pt.is_forecast,
            "temperature_c": pt.temperature_c,
            "humidity_pct": pt.humidity_pct,
            "solar_radiation_wm2": pt.solar_radiation_wm2,
            "wind_speed_ms": pt.wind_speed_ms,
            "source": pt.source,
        }
        for pt in points_list
    ]

    batch_size = 2000
    for i in range(0, len(rows), batch_size):
        batch = rows[i : i + batch_size]
        stmt = sqlite_insert(WeatherTimeSeries).values(batch)
        stmt = stmt.on_conflict_do_update(
            index_elements=["city_id", "timestamp", "is_forecast"],
            set_={
                "temperature_c": stmt.excluded.temperature_c,
                "humidity_pct": stmt.excluded.humidity_pct,
                "solar_radiation_wm2": stmt.excluded.solar_radiation_wm2,
                "wind_speed_ms": stmt.excluded.wind_speed_ms,
                "source": stmt.excluded.source,
            },
        )
        db.execute(stmt)
    db.commit()
    return len(rows)
