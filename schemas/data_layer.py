"""Pydantic schemas for the GRIDMIND data layer REST API."""

from datetime import datetime
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field


class CityOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    lat: float
    lng: float
    timezone_name: str
    zone_count: int = 0


class ZoneOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    city_id: int
    name: str
    zone_type: Literal["residential", "commercial", "industrial"]
    lat: float
    lng: float
    radius_km: float
    polygon: list[list[float]] = Field(default_factory=list)
    population: int
    base_load_mw: float
    grid_capacity_mw: float = 45.0
    solar_capacity_mw: float = 8.0
    wind_capacity_mw: float = 2.0
    ac_sensitivity: float
    heating_sensitivity: float
    latest_load_mw: float | None = None
    latest_timestamp: datetime | None = None


class ZoneCapacityUpdate(BaseModel):
    solar_capacity_mw: float = Field(..., ge=0.0, le=500.0)
    wind_capacity_mw: float = Field(..., ge=0.0, le=500.0)


class WeatherPointOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    timestamp: datetime
    is_forecast: bool
    temperature_c: float
    humidity_pct: float = 60.0
    solar_radiation_wm2: float
    wind_speed_ms: float
    source: str


class WeatherResponse(BaseModel):
    city: str
    count: int
    points: list[WeatherPointOut]


class ConsumptionPointOut(BaseModel):
    timestamp: datetime
    zone_id: int
    zone_name: str | None = None
    load_mw: float
    base_component_mw: float
    ac_component_mw: float
    heating_component_mw: float
    temperature_c: float


class ConsumptionResponse(BaseModel):
    city: str
    resolution: Literal["hourly", "daily"]
    count: int
    points: list[ConsumptionPointOut]


class ZoneConsumptionSummary(BaseModel):
    zone_id: int
    zone_name: str
    zone_type: str
    lat: float
    lng: float
    hours_count: int
    avg_load_mw: float
    min_load_mw: float
    max_load_mw: float
    total_energy_mwh: float
    avg_ac_share_pct: float
    avg_heating_share_pct: float
    peak_timestamp: datetime | None = None


class ConsumptionSummaryResponse(BaseModel):
    city: str
    total_avg_load_mw: float
    total_peak_load_mw: float
    total_energy_mwh: float
    zones: list[ZoneConsumptionSummary]


class SeedResponse(BaseModel):
    city: str
    zones_created: int
    weather_records: int
    consumption_records: int
    weather_source: str
    message: str
