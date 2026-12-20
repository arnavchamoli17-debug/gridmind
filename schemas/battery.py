"""Pydantic schemas for the GRIDMIND Battery Storage & Dispatch module."""

from datetime import datetime
from typing import Literal
from pydantic import BaseModel, Field


class BatterySimulationRequest(BaseModel):
    city: str = "Dehradun"
    zone_id: int | None = None
    horizon: Literal["24h", "7d"] = "24h"
    capacity_mwh: float = Field(default=60.0, gt=0.0, le=2000.0)
    charge_rate_mw: float = Field(default=15.0, gt=0.0, le=500.0)
    discharge_rate_mw: float = Field(default=15.0, gt=0.0, le=500.0)
    efficiency: float = Field(default=0.90, ge=0.50, le=1.0)
    initial_soc_pct: float = Field(default=50.0, ge=5.0, le=95.0)


class BatteryPointOut(BaseModel):
    timestamp: datetime
    net_load_before_mw: float
    net_load_after_mw: float
    battery_power_mw: float  # positive = charging, negative = discharging
    action: Literal["charge", "discharge", "idle"]
    soc_pct: float
    soc_mwh: float
    stress_before: float
    stress_after: float


class BatterySimulationResponse(BaseModel):
    city: str
    horizon: Literal["24h", "7d"]
    capacity_mwh: float
    charge_rate_mw: float
    discharge_rate_mw: float
    efficiency: float
    peak_before_mw: float
    peak_after_mw: float
    peak_shaving_mw: float
    total_charged_mwh: float
    total_discharged_mwh: float
    overload_hours_before: int
    overload_hours_after: int
    avg_stress_before: float
    avg_stress_after: float
    points: list[BatteryPointOut]
