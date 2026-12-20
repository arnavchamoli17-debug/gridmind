"""Pydantic schemas for the GRIDMIND Renewable Generation module."""

from datetime import datetime
from typing import Literal
from pydantic import BaseModel, Field


class ZoneCapacityOverride(BaseModel):
    zone_id: int
    solar_capacity_mw: float = Field(..., ge=0.0, le=500.0)
    wind_capacity_mw: float = Field(..., ge=0.0, le=500.0)


class RenewablesForecastRequest(BaseModel):
    city: str = "Dehradun"
    zone_id: int | None = None
    horizon: Literal["24h", "7d"] = "24h"
    capacity_overrides: list[ZoneCapacityOverride] = Field(default_factory=list)


class RenewablePointOut(BaseModel):
    timestamp: datetime
    zone_id: int
    zone_name: str
    irradiance_wm2: float
    wind_speed_ms: float
    temperature_c: float
    solar_mw: float
    wind_mw: float
    total_renewable_mw: float
    demand_mw: float
    net_load_mw: float
    curtailment_mw: float
    temp_derating_factor: float


class ZoneRenewableSummary(BaseModel):
    zone_id: int
    zone_name: str
    zone_type: str
    solar_capacity_mw: float
    wind_capacity_mw: float
    panel_area_m2: float
    panel_efficiency: float
    total_solar_mwh: float
    total_wind_mwh: float
    total_renewable_mwh: float
    total_demand_mwh: float
    renewable_share_pct: float
    peak_renewable_mw: float


class RenewablesForecastResponse(BaseModel):
    city: str
    horizon: Literal["24h", "7d"]
    total_solar_capacity_mw: float
    total_wind_capacity_mw: float
    total_renewable_mwh: float
    total_demand_mwh: float
    overall_renewable_share_pct: float
    peak_renewable_mw: float
    zone_summaries: list[ZoneRenewableSummary]
    points: list[RenewablePointOut]
