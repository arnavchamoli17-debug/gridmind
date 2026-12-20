"""FastAPI router for Grid Stress Analysis and Battery Storage endpoints."""

from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.schemas.battery import BatterySimulationRequest, BatterySimulationResponse
from app.schemas.grid_stress import GridStressResponse
from app.services.battery_optimization import run_battery_simulation
from app.services.grid_stress_analysis import run_grid_stress_analysis

router = APIRouter(tags=["Grid Stress & Battery"])


@router.get("/grid/stress", response_model=GridStressResponse)
def get_grid_stress(
    city: str = Query(default=settings.default_city),
    zone_id: int | None = Query(default=None),
    horizon: Literal["24h", "7d"] = Query(default="24h"),
    db: Session = Depends(get_db),
) -> GridStressResponse:
    """Compute hourly net load, surplus/deficit/overload flags, and 0-100 stress scores."""
    try:
        return run_grid_stress_analysis(db, city_name=city, zone_id=zone_id, horizon=horizon)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/battery/simulate", response_model=BatterySimulationResponse)
def simulate_battery_get(
    city: str = Query(default=settings.default_city),
    zone_id: int | None = Query(default=None),
    horizon: Literal["24h", "7d"] = Query(default="24h"),
    capacity_mwh: float = Query(default=60.0, gt=0.0, le=2000.0),
    charge_rate_mw: float = Query(default=15.0, gt=0.0, le=500.0),
    discharge_rate_mw: float = Query(default=15.0, gt=0.0, le=500.0),
    efficiency: float = Query(default=0.90, ge=0.50, le=1.0),
    initial_soc_pct: float = Query(default=50.0, ge=5.0, le=95.0),
    db: Session = Depends(get_db),
) -> BatterySimulationResponse:
    """Simulate battery charging on surplus and discharging at peaks."""
    try:
        return run_battery_simulation(
            db,
            city_name=city,
            zone_id=zone_id,
            horizon=horizon,
            capacity_mwh=capacity_mwh,
            charge_rate_mw=charge_rate_mw,
            discharge_rate_mw=discharge_rate_mw,
            efficiency=efficiency,
            initial_soc_pct=initial_soc_pct,
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/battery/simulate", response_model=BatterySimulationResponse)
def simulate_battery_post(
    payload: BatterySimulationRequest,
    db: Session = Depends(get_db),
) -> BatterySimulationResponse:
    """Simulate battery charging on surplus and discharging at peaks (JSON body)."""
    try:
        return run_battery_simulation(
            db,
            city_name=payload.city,
            zone_id=payload.zone_id,
            horizon=payload.horizon,
            capacity_mwh=payload.capacity_mwh,
            charge_rate_mw=payload.charge_rate_mw,
            discharge_rate_mw=payload.discharge_rate_mw,
            efficiency=payload.efficiency,
            initial_soc_pct=payload.initial_soc_pct,
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
