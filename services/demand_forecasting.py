"""Demand forecasting service using scikit-learn HistGradientBoostingRegressor."""

from __future__ import annotations

from datetime import datetime, timedelta
import threading
from typing import Literal

import numpy as np
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.metrics import mean_absolute_error
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.data_layer import (
    City,
    ConsumptionTimeSeries,
    GridZone,
    WeatherTimeSeries,
)
from app.schemas.forecast import (
    DemandForecastResponse,
    ForecastPointOut,
    ValidationPointOut,
    ZoneForecastMetrics,
)

_ZONE_TYPE_MAP: dict[str, int] = {
    "residential": 0,
    "commercial": 1,
    "industrial": 2,
}

_FORECAST_LOCK = threading.Lock()
_FORECAST_CACHE: dict[tuple, DemandForecastResponse] = {}

# Fixed-date Indian public holidays (month, day) relevant to Dehradun
_PUBLIC_HOLIDAYS: set[tuple[int, int]] = {
    (1, 1),   # New Year's Day
    (1, 26),  # Republic Day
    (3, 14),  # Holi (approx)
    (4, 14),  # Ambedkar Jayanti
    (5, 1),   # Labour Day
    (8, 15),  # Independence Day
    (10, 2),  # Gandhi Jayanti
    (10, 20), # Dussehra (approx)
    (11, 5),  # Diwali (approx)
    (11, 9),  # Uttarakhand Foundation Day
    (12, 25), # Christmas Day
}

FEATURE_NAMES: list[str] = [
    "hour",
    "weekday",
    "month",
    "temperature",
    "humidity",
    "holiday_flag",
    "zone_type",
    "zone_base_load_mw",
]


def _is_holiday(ts: datetime) -> int:
    return 1 if (ts.month, ts.day) in _PUBLIC_HOLIDAYS else 0


def _build_feature_row(
    ts: datetime,
    temperature_c: float,
    humidity_pct: float,
    zone_type_code: int,
    base_load_mw: float,
) -> list[float]:
    return [
        float(ts.hour),
        float(ts.weekday()),
        float(ts.month),
        float(temperature_c),
        float(humidity_pct),
        float(_is_holiday(ts)),
        float(zone_type_code),
        float(base_load_mw),
    ]


def _safe_mape(y_true: np.ndarray, y_pred: np.ndarray) -> float:
    mask = np.abs(y_true) > 1e-6
    if not np.any(mask):
        return 0.0
    return float(np.mean(np.abs((y_true[mask] - y_pred[mask]) / y_true[mask])) * 100.0)


def run_demand_forecast(
    db: Session,
    city_name: str = "Dehradun",
    zone_id: int | None = None,
    horizon: Literal["24h", "7d", "both"] = "both",
) -> DemandForecastResponse:
    """
    Train a scikit-learn Gradient Boosting demand forecasting model on historical
    zone consumption + weather data, evaluate MAE & MAPE on a recent holdout window,
    and forecast the next 24 hours and 7 days per zone.
    """
    city = db.scalar(select(City).where(City.name.ilike(city_name)))
    if city is None:
        raise ValueError(f"City '{city_name}' not found.")

    zone_stmt = select(GridZone).where(GridZone.city_id == city.id).order_by(GridZone.id.asc())
    if zone_id is not None:
        zone_stmt = zone_stmt.where(GridZone.id == zone_id)
    zones = list(db.scalars(zone_stmt).all())
    if not zones:
        raise ValueError(f"No zones found for city '{city.name}'.")

    zone_by_id = {z.id: z for z in zones}
    zone_ids = list(zone_by_id.keys())

    cons_count, max_cons_ts = db.execute(
        select(func.count(ConsumptionTimeSeries.id), func.max(ConsumptionTimeSeries.timestamp)).where(
            ConsumptionTimeSeries.zone_id.in_(zone_ids)
        )
    ).one()
    if (cons_count or 0) < 48 or max_cons_ts is None:
        raise ValueError("Insufficient historical consumption data to train forecasting model.")

    cache_key = (city.id, tuple(zone_ids), horizon, int(cons_count), max_cons_ts)
    with _FORECAST_LOCK:
        cached = _FORECAST_CACHE.get(cache_key)
        if cached is not None:
            return cached
        res = _run_demand_forecast_uncached(db, city, zones, zone_by_id, zone_ids, horizon)
        _FORECAST_CACHE[cache_key] = res
        return res


def _run_demand_forecast_uncached(
    db: Session,
    city: City,
    zones: list[GridZone],
    zone_by_id: dict[int, GridZone],
    zone_ids: list[int],
    horizon: Literal["24h", "7d", "both"],
) -> DemandForecastResponse:
    # Load weather lookup (historical + forecast)
    weather_rows = db.scalars(
        select(WeatherTimeSeries)
        .where(WeatherTimeSeries.city_id == city.id)
        .order_by(WeatherTimeSeries.timestamp.asc())
    ).all()
    weather_by_ts: dict[datetime, WeatherTimeSeries] = {}
    forecast_weather: list[WeatherTimeSeries] = []
    for w in weather_rows:
        weather_by_ts[w.timestamp] = w
        if w.is_forecast:
            forecast_weather.append(w)

    # Load historical consumption for target zones
    cons_rows = db.scalars(
        select(ConsumptionTimeSeries)
        .where(ConsumptionTimeSeries.zone_id.in_(zone_ids))
        .order_by(ConsumptionTimeSeries.timestamp.asc())
    ).all()

    # Build feature matrix X and target vector y
    timestamps: list[datetime] = []
    row_zone_ids: list[int] = []
    X_list: list[list[float]] = []
    y_list: list[float] = []

    for c in cons_rows:
        z = zone_by_id[c.zone_id]
        w = weather_by_ts.get(c.timestamp)
        hum = w.humidity_pct if w is not None else 60.0
        temp = w.temperature_c if w is not None else c.temperature_c
        X_list.append(
            _build_feature_row(
                ts=c.timestamp,
                temperature_c=temp,
                humidity_pct=hum,
                zone_type_code=_ZONE_TYPE_MAP.get(z.zone_type, 0),
                base_load_mw=z.base_load_mw,
            )
        )
        y_list.append(c.load_mw)
        timestamps.append(c.timestamp)
        row_zone_ids.append(c.zone_id)

    X = np.asarray(X_list, dtype=np.float64)
    y = np.asarray(y_list, dtype=np.float64)
    ts_arr = np.asarray(timestamps)
    z_arr = np.asarray(row_zone_ids)

    # Time-based holdout: last 7 days (168 hours) or 20% if dataset is short
    max_ts = max(timestamps)
    min_ts = min(timestamps)
    total_hours = (max_ts - min_ts).total_seconds() / 3600.0
    holdout_hours = 168 if total_hours >= 336 else max(12, int(total_hours * 0.2))
    split_ts = max_ts - timedelta(hours=holdout_hours)

    train_mask = ts_arr <= split_ts
    test_mask = ts_arr > split_ts

    model = HistGradientBoostingRegressor(
        max_iter=200,
        learning_rate=0.06,
        max_depth=6,
        min_samples_leaf=20,
        categorical_features=[6],  # zone_type
        random_state=42,
    )
    model.fit(X[train_mask], y[train_mask])

    y_test = y[test_mask]
    y_test_pred = np.maximum(0.5, model.predict(X[test_mask]))

    overall_mae = float(mean_absolute_error(y_test, y_test_pred))
    overall_mape = _safe_mape(y_test, y_test_pred)
    residual_std = float(np.std(y_test - y_test_pred))

    # Refit on all historical data before predicting future 24h / 7d
    model.fit(X, y)

    # Build future weather horizon (next 168 hours)
    forecast_weather_sorted = sorted(forecast_weather, key=lambda w: w.timestamp)[:168]
    if not forecast_weather_sorted:
        # Fallback: take last 168 historical weather points shifted forward
        hist_tail = [w for w in weather_rows if not w.is_forecast][-168:]
        forecast_weather_sorted = [
            WeatherTimeSeries(
                city_id=city.id,
                timestamp=max_ts + timedelta(hours=idx + 1),
                is_forecast=True,
                temperature_c=w.temperature_c,
                humidity_pct=w.humidity_pct,
                solar_radiation_wm2=w.solar_radiation_wm2,
                wind_speed_ms=w.wind_speed_ms,
                source="persistence-fallback",
            )
            for idx, w in enumerate(hist_tail)
        ]

    # Validation comparison (last 48 hours of holdout for crisp chart readability)
    val_cutoff = max_ts - timedelta(hours=48)
    validation_comparison: list[ValidationPointOut] = []
    test_indices = np.where(test_mask)[0]
    for idx_in_test, global_idx in enumerate(test_indices):
        ts_val = timestamps[global_idx]
        if ts_val < val_cutoff:
            continue
        zid = int(row_zone_ids[global_idx])
        actual = float(y_test[idx_in_test])
        pred = float(y_test_pred[idx_in_test])
        validation_comparison.append(
            ValidationPointOut(
                timestamp=ts_val,
                zone_id=zid,
                zone_name=zone_by_id[zid].name,
                actual_mw=round(actual, 2),
                predicted_mw=round(pred, 2),
                error_mw=round(pred - actual, 2),
            )
        )

    # Forecast 24h & 7d per zone + per-zone MAE/MAPE
    forecast_24h: list[ForecastPointOut] = []
    forecast_7d: list[ForecastPointOut] = []
    zone_metrics: list[ZoneForecastMetrics] = []

    for z in zones:
        z_test_mask = z_arr[test_mask] == z.id
        z_true = y_test[z_test_mask]
        z_pred = y_test_pred[z_test_mask]
        z_mae = float(mean_absolute_error(z_true, z_pred)) if len(z_true) > 0 else overall_mae
        z_mape = _safe_mape(z_true, z_pred) if len(z_true) > 0 else overall_mape

        z_code = _ZONE_TYPE_MAP.get(z.zone_type, 0)
        fut_X = np.asarray(
            [
                _build_feature_row(
                    ts=w.timestamp,
                    temperature_c=w.temperature_c,
                    humidity_pct=w.humidity_pct,
                    zone_type_code=z_code,
                    base_load_mw=z.base_load_mw,
                )
                for w in forecast_weather_sorted
            ],
            dtype=np.float64,
        )
        fut_preds = np.maximum(0.5, model.predict(fut_X))
        ci_band = 1.645 * residual_std

        z_7d_points: list[ForecastPointOut] = []
        for w, pred_val in zip(forecast_weather_sorted, fut_preds):
            p = float(pred_val)
            pt = ForecastPointOut(
                timestamp=w.timestamp,
                zone_id=z.id,
                zone_name=z.name,
                zone_type=z.zone_type,
                predicted_mw=round(p, 2),
                lower_mw=round(max(0.2, p - ci_band), 2),
                upper_mw=round(p + ci_band, 2),
                temperature_c=round(w.temperature_c, 2),
                humidity_pct=round(w.humidity_pct, 1),
            )
            z_7d_points.append(pt)

        z_24h_points = z_7d_points[:24]
        if horizon in ("24h", "both"):
            forecast_24h.extend(z_24h_points)
        if horizon in ("7d", "both"):
            forecast_7d.extend(z_7d_points)

        preds_24 = [p.predicted_mw for p in z_24h_points] or [0.0]
        preds_7d = [p.predicted_mw for p in z_7d_points] or [0.0]
        zone_metrics.append(
            ZoneForecastMetrics(
                zone_id=z.id,
                zone_name=z.name,
                zone_type=z.zone_type,
                mae_mw=round(z_mae, 3),
                mape_pct=round(z_mape, 2),
                next_24h_peak_mw=round(max(preds_24), 2),
                next_24h_avg_mw=round(sum(preds_24) / len(preds_24), 2),
                next_7d_peak_mw=round(max(preds_7d), 2),
                next_7d_avg_mw=round(sum(preds_7d) / len(preds_7d), 2),
            )
        )

    return DemandForecastResponse(
        city=city.name,
        model_name="HistGradientBoostingRegressor (scikit-learn)",
        features=FEATURE_NAMES,
        train_samples=int(np.sum(train_mask)),
        test_samples=int(np.sum(test_mask)),
        overall_mae_mw=round(overall_mae, 3),
        overall_mape_pct=round(overall_mape, 2),
        horizon_requested=horizon,
        zone_metrics=zone_metrics,
        validation_comparison=validation_comparison,
        forecast_24h=forecast_24h,
        forecast_7d=forecast_7d,
    )
