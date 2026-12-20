"""FastAPI router for Demand Forecasting endpoints."""

from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.schemas.forecast import DemandForecastResponse
from app.schemas.renewables import RenewablesForecastRequest, RenewablesForecastResponse
from app.services.demand_forecasting import run_demand_forecast
from app.services.renewable_generation import run_renewables_forecast

router = APIRouter(prefix="/forecast", tags=["Forecasting"])


@router.get("/demand", response_model=DemandForecastResponse)
@router.post("/demand", response_model=DemandForecastResponse)
def forecast_demand(
    city: str = Query(default=settings.default_city),
    zone_id: int | None = Query(default=None),
    horizon: Literal["24h", "7d", "both"] = Query(default="both"),
    db: Session = Depends(get_db),
) -> DemandForecastResponse:
    """Train/evaluate Gradient Boosting demand model and return 24h & 7d forecasts with MAE/MAPE."""
    try:
        return run_demand_forecast(db, city_name=city, zone_id=zone_id, horizon=horizon)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/renewables", response_model=RenewablesForecastResponse)
def forecast_renewables_get(
    city: str = Query(default=settings.default_city),
    zone_id: int | None = Query(default=None),
    horizon: Literal["24h", "7d"] = Query(default="24h"),
    db: Session = Depends(get_db),
) -> RenewablesForecastResponse:
    """Forecast solar + wind generation vs. demand using zone capacities and weather."""
    try:
        return run_renewables_forecast(db, city_name=city, zone_id=zone_id, horizon=horizon)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/renewables", response_model=RenewablesForecastResponse)
def forecast_renewables_post(
    payload: RenewablesForecastRequest,
    db: Session = Depends(get_db),
) -> RenewablesForecastResponse:
    """Forecast solar + wind generation vs. demand with optional per-zone capacity overrides."""
    try:
        return run_renewables_forecast(
            db,
            city_name=payload.city,
            zone_id=payload.zone_id,
            horizon=payload.horizon,
            capacity_overrides=payload.capacity_overrides,
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
