"""FastAPI router for the GRIDMIND Multi-Objective Optimization Engine."""

from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.schemas.optimization import OptimizationRequest, OptimizationResponse
from app.services.optimization_engine import run_optimization_engine

router = APIRouter(tags=["Optimization Engine"])


@router.post("/optimize", response_model=OptimizationResponse)
def optimize_grid_post(
    payload: OptimizationRequest,
    db: Session = Depends(get_db),
) -> OptimizationResponse:
    """Run multi-objective LP optimization for renewables, BESS, and flexible load shifting."""
    try:
        return run_optimization_engine(db, payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/optimize", response_model=OptimizationResponse)
def optimize_grid_get(
    city: str = Query(default=settings.default_city),
    zone_id: int | None = Query(default=None),
    horizon: Literal["24h", "7d"] = Query(default="24h"),
    budget_usd: float = Query(default=2_000_000_000.0, ge=0.0, le=50_000_000_000.0),
    weight_cost: float = Query(default=0.35, ge=0.0, le=1.0),
    weight_peak: float = Query(default=0.25, ge=0.0, le=1.0),
    weight_carbon: float = Query(default=0.25, ge=0.0, le=1.0),
    weight_unmet: float = Query(default=0.15, ge=0.0, le=1.0),
    max_add_solar_per_zone_mw: float = Query(default=30.0, ge=0.0, le=200.0),
    max_add_wind_per_zone_mw: float = Query(default=20.0, ge=0.0, le=200.0),
    max_add_battery_mwh: float = Query(default=150.0, ge=0.0, le=1000.0),
    flexible_load_pct: float = Query(default=15.0, ge=0.0, le=40.0),
    db: Session = Depends(get_db),
) -> OptimizationResponse:
    """Run multi-objective LP optimization via query parameters."""
    req = OptimizationRequest(
        city=city,
        zone_id=zone_id,
        horizon=horizon,
        budget_usd=budget_usd,
        weight_cost=weight_cost,
        weight_peak=weight_peak,
        weight_carbon=weight_carbon,
        weight_unmet=weight_unmet,
        max_add_solar_per_zone_mw=max_add_solar_per_zone_mw,
        max_add_wind_per_zone_mw=max_add_wind_per_zone_mw,
        max_add_battery_mwh=max_add_battery_mwh,
        flexible_load_pct=flexible_load_pct,
    )
    try:
        return run_optimization_engine(db, req)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
