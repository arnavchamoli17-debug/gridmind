"""Pydantic schemas for the GRIDMIND Grid Stress Analysis module."""

from datetime import datetime
from typing import Literal
from pydantic import BaseModel, Field


StressStatus = Literal["surplus", "normal", "elevated", "peak_overload"]


class GridStressPointOut(BaseModel):
    timestamp: datetime
    zone_id: int
    zone_name: str
    demand_mw: float
    renewable_mw: float
    net_load_mw: float
    grid_capacity_mw: float
    loading_pct: float
    is_surplus: bool
    is_deficit: bool
    is_peak_overload: bool
    status: StressStatus
    stress_score: float


class ZoneStressSummary(BaseModel):
    zone_id: int
    zone_name: str
    zone_type: str
    lat: float
    lng: float
    polygon: list[list[float]] = Field(default_factory=list)
    grid_capacity_mw: float
    avg_net_load_mw: float
    peak_net_load_mw: float
    min_net_load_mw: float
    avg_stress_score: float
    max_stress_score: float
    surplus_hours: int
    deficit_hours: int
    overload_hours: int
    risk_tier: Literal["low", "moderate", "high", "critical"]


class GridStressResponse(BaseModel):
    city: str
    horizon: Literal["24h", "7d"]
    city_avg_stress_score: float
    city_max_stress_score: float
    total_overload_hours: int
    total_surplus_hours: int
    total_deficit_hours: int
    zone_summaries: list[ZoneStressSummary]
    points: list[GridStressPointOut]
