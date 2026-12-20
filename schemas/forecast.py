"""Pydantic schemas for the GRIDMIND Demand Forecasting module."""

from datetime import datetime
from typing import Literal
from pydantic import BaseModel, Field


class ForecastPointOut(BaseModel):
    timestamp: datetime
    zone_id: int
    zone_name: str
    zone_type: str
    predicted_mw: float
    lower_mw: float
    upper_mw: float
    temperature_c: float
    humidity_pct: float


class ValidationPointOut(BaseModel):
    timestamp: datetime
    zone_id: int
    zone_name: str
    actual_mw: float
    predicted_mw: float
    error_mw: float


class ZoneForecastMetrics(BaseModel):
    zone_id: int
    zone_name: str
    zone_type: str
    mae_mw: float
    mape_pct: float
    next_24h_peak_mw: float
    next_24h_avg_mw: float
    next_7d_peak_mw: float
    next_7d_avg_mw: float


class DemandForecastResponse(BaseModel):
    city: str
    model_name: str
    features: list[str]
    train_samples: int
    test_samples: int
    overall_mae_mw: float
    overall_mape_pct: float
    horizon_requested: Literal["24h", "7d", "both"] = "both"
    zone_metrics: list[ZoneForecastMetrics]
    validation_comparison: list[ValidationPointOut] = Field(default_factory=list)
    forecast_24h: list[ForecastPointOut] = Field(default_factory=list)
    forecast_7d: list[ForecastPointOut] = Field(default_factory=list)
