"""FastAPI router for the GRIDMIND Digital Twin Scenario Simulator."""

from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.schemas.simulation import ScenarioRequest, SimulationResponse
from app.services.scenario_simulation import run_scenario_simulation

router = APIRouter(tags=["Scenario Simulator"])


@router.post("/simulate", response_model=SimulationResponse)
def simulate_scenario_post(
    payload: ScenarioRequest,
    db: Session = Depends(get_db),
) -> SimulationResponse:
    """Run a digital twin what-if scenario and return before/after comparison."""
    try:
        return run_scenario_simulation(db, payload)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/simulate", response_model=SimulationResponse)
def simulate_scenario_get(
    city: str = Query(default=settings.default_city),
    zone_id: int | None = Query(default=None),
    horizon: Literal["24h", "7d"] = Query(default="24h"),
    heatwave: bool = Query(default=False),
    cold_wave: bool = Query(default=False),
    cloudy_week: bool = Query(default=False),
    temperature_delta_c: float = Query(default=0.0, ge=-20.0, le=20.0),
    demand_growth_pct: float = Query(default=0.0, ge=-50.0, le=150.0),
    new_solar_farm_mw: float = Query(default=0.0, ge=0.0, le=500.0),
    added_battery_mwh: float = Query(default=0.0, ge=0.0, le=1000.0),
    ev_adoption_pct: float = Query(default=0.0, ge=0.0, le=100.0),
    db: Session = Depends(get_db),
) -> SimulationResponse:
    """Run a digital twin what-if scenario via query parameters."""
    req = ScenarioRequest(
        city=city,
        zone_id=zone_id,
        horizon=horizon,
        heatwave=heatwave,
        cold_wave=cold_wave,
        cloudy_week=cloudy_week,
        temperature_delta_c=temperature_delta_c,
        demand_growth_pct=demand_growth_pct,
        new_solar_farm_mw=new_solar_farm_mw,
        added_battery_mwh=added_battery_mwh,
        ev_adoption_pct=ev_adoption_pct,
    )
    try:
        return run_scenario_simulation(db, req)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
