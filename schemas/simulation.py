"""Pydantic schemas for the GRIDMIND Digital Twin Scenario Simulator."""

from datetime import datetime
from typing import Literal
from pydantic import BaseModel, Field


class ScenarioRequest(BaseModel):
    city: str = "Dehradun"
    zone_id: int | None = None
    horizon: Literal["24h", "7d"] = "24h"
    heatwave: bool = False
    cold_wave: bool = False
    cloudy_week: bool = False
    temperature_delta_c: float = Field(default=0.0, ge=-20.0, le=20.0)
    demand_growth_pct: float = Field(default=0.0, ge=-50.0, le=150.0)
    new_solar_farm_mw: float = Field(default=0.0, ge=0.0, le=500.0)
    added_battery_mwh: float = Field(default=0.0, ge=0.0, le=1000.0)
    ev_adoption_pct: float = Field(default=0.0, ge=0.0, le=100.0)


class ScenarioMetrics(BaseModel):
    peak_load_mw: float
    total_demand_mwh: float
    total_renewable_mwh: float
    deficit_hours: int
    overload_hours: int
    avg_stress_score: float
    max_stress_score: float
    estimated_cost_usd: float
    co2_emissions_tons: float


class ScenarioDelta(BaseModel):
    peak_load_mw: float
    peak_load_pct: float
    deficit_hours: int
    overload_hours: int
    avg_stress_score: float
    estimated_cost_usd: float
    cost_pct: float
    co2_emissions_tons: float
    co2_pct: float


class ScenarioTimelinePoint(BaseModel):
    timestamp: datetime
    baseline_demand_mw: float
    scenario_demand_mw: float
    baseline_renewable_mw: float
    scenario_renewable_mw: float
    baseline_net_load_mw: float
    scenario_net_load_mw: float
    baseline_stress: float
    scenario_stress: float


class SimulationResponse(BaseModel):
    city: str
    horizon: Literal["24h", "7d"]
    active_scenarios: list[str]
    baseline: ScenarioMetrics
    scenario: ScenarioMetrics
    delta: ScenarioDelta
    timeline: list[ScenarioTimelinePoint]
