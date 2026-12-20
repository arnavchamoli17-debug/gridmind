"""Pydantic schemas for the GRIDMIND Multi-Objective Optimization Engine."""

from datetime import datetime
from typing import Literal
from pydantic import BaseModel, Field


class OptimizationRequest(BaseModel):
    city: str = "Dehradun"
    zone_id: int | None = None
    horizon: Literal["24h", "7d"] = "24h"
    budget_usd: float = Field(default=2_000_000_000.0, ge=0.0, le=50_000_000_000.0)
    weight_cost: float = Field(default=0.35, ge=0.0, le=1.0)
    weight_peak: float = Field(default=0.25, ge=0.0, le=1.0)
    weight_carbon: float = Field(default=0.25, ge=0.0, le=1.0)
    weight_unmet: float = Field(default=0.15, ge=0.0, le=1.0)
    max_add_solar_per_zone_mw: float = Field(default=30.0, ge=0.0, le=200.0)
    max_add_wind_per_zone_mw: float = Field(default=20.0, ge=0.0, le=200.0)
    max_add_battery_mwh: float = Field(default=150.0, ge=0.0, le=1000.0)
    flexible_load_pct: float = Field(default=15.0, ge=0.0, le=40.0)


class ZoneExpansionDecision(BaseModel):
    zone_id: int
    zone_name: str
    zone_type: str
    existing_solar_mw: float
    add_solar_mw: float
    existing_wind_mw: float
    add_wind_mw: float
    shifted_load_mwh: float
    peak_hours_shifted_from: list[int]
    off_peak_hours_shifted_to: list[int]


class OptimizedBatteryDecision(BaseModel):
    base_capacity_mwh: float
    added_capacity_mwh: float
    total_capacity_mwh: float
    power_rating_mw: float
    total_charged_mwh: float
    total_discharged_mwh: float


class OptimizedTimelinePoint(BaseModel):
    timestamp: datetime
    baseline_net_load_mw: float
    optimized_net_load_mw: float
    battery_dispatch_mw: float  # + = charge, - = discharge
    soc_mwh: float
    shifted_out_mw: float
    shifted_in_mw: float
    unmet_demand_mw: float


class RankedRecommendation(BaseModel):
    rank: int
    category: Literal["solar", "wind", "battery", "load_shifting"]
    title: str
    description: str
    zone_name: str | None = None
    expected_cost_savings_usd: float
    expected_co2_reduction_tons: float
    expected_peak_reduction_mw: float
    capex_usd: float
    payback_years: float | None = None


class OptimizationSummary(BaseModel):
    baseline_cost_usd: float
    optimized_cost_usd: float
    cost_savings_usd: float
    cost_savings_pct: float
    baseline_peak_mw: float
    optimized_peak_mw: float
    peak_reduction_mw: float
    peak_reduction_pct: float
    baseline_co2_tons: float
    optimized_co2_tons: float
    co2_reduction_tons: float
    co2_reduction_pct: float
    baseline_unmet_mwh: float
    optimized_unmet_mwh: float
    budget_used_usd: float
    budget_usd: float


class OptimizationResponse(BaseModel):
    city: str
    horizon: Literal["24h", "7d"]
    solver_status: str
    weights: dict[str, float]
    summary: OptimizationSummary
    zone_decisions: list[ZoneExpansionDecision]
    battery_decision: OptimizedBatteryDecision
    recommendations: list[RankedRecommendation]
    timeline: list[OptimizedTimelinePoint]
