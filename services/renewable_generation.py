"""Renewable generation physics service (Solar PV + Wind Turbine Power Curve)."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.data_layer import City, GridZone, WeatherTimeSeries
from app.schemas.renewables import (
    RenewablePointOut,
    RenewablesForecastResponse,
    ZoneCapacityOverride,
    ZoneRenewableSummary,
)
from app.services.demand_forecasting import run_demand_forecast

# Solar PV physical constants
PANEL_EFFICIENCY = 0.20          # 20% STC module efficiency
SYSTEM_EFFICIENCY = 0.86         # Inverter, wiring, and soiling efficiency
STC_IRRADIANCE_WM2 = 1000.0      # Standard Test Conditions irradiance
NOCT_C = 45.0                    # Nominal Operating Cell Temperature
TEMP_COEFF_PER_C = 0.004         # -0.4% / degC above 25 C

# Wind turbine power curve constants (urban/peri-urban class)
WIND_CUT_IN_MS = 3.0
WIND_RATED_MS = 12.0
WIND_CUT_OUT_MS = 25.0


def compute_solar_output_mw(
    capacity_mw: float,
    irradiance_wm2: float,
    ambient_temp_c: float,
) -> tuple[float, float, float]:
    """
    Compute solar PV output (MW) from irradiance, derived panel area, efficiency,
    and cell temperature derating.

    Returns: (solar_mw, panel_area_m2, temp_derating_factor)
    """
    if capacity_mw <= 0.0:
        return 0.0, 0.0, 1.0

    # Panel area needed to achieve capacity_mw at STC (1000 W/m2, 20% module efficiency)
    panel_area_m2 = (capacity_mw * 1_000_000.0) / (STC_IRRADIANCE_WM2 * PANEL_EFFICIENCY)

    if irradiance_wm2 <= 0.0:
        return 0.0, panel_area_m2, 1.0

    cell_temp_c = ambient_temp_c + ((NOCT_C - 20.0) / 800.0) * irradiance_wm2
    temp_derating = max(0.65, 1.0 - TEMP_COEFF_PER_C * max(0.0, cell_temp_c - 25.0))

    raw_watts = irradiance_wm2 * panel_area_m2 * PANEL_EFFICIENCY * SYSTEM_EFFICIENCY * temp_derating
    solar_mw = min(capacity_mw, max(0.0, raw_watts / 1_000_000.0))
    return round(solar_mw, 3), round(panel_area_m2, 1), round(temp_derating, 4)


def compute_wind_output_mw(capacity_mw: float, wind_speed_ms: float) -> float:
    """Compute wind output (MW) using a piecewise cubic turbine power curve."""
    if capacity_mw <= 0.0 or wind_speed_ms < WIND_CUT_IN_MS or wind_speed_ms >= WIND_CUT_OUT_MS:
        return 0.0
    if wind_speed_ms >= WIND_RATED_MS:
        return round(capacity_mw, 3)

    numerator = (wind_speed_ms ** 3) - (WIND_CUT_IN_MS ** 3)
    denominator = (WIND_RATED_MS ** 3) - (WIND_CUT_IN_MS ** 3)
    return round(capacity_mw * (numerator / denominator), 3)


def run_renewables_forecast(
    db: Session,
    city_name: str = "Dehradun",
    zone_id: int | None = None,
    horizon: Literal["24h", "7d"] = "24h",
    capacity_overrides: list[ZoneCapacityOverride] | None = None,
) -> RenewablesForecastResponse:
    """Forecast solar + wind generation vs. predicted demand per zone."""
    city = db.scalar(select(City).where(City.name.ilike(city_name)))
    if city is None:
        raise ValueError(f"City '{city_name}' not found.")

    zone_stmt = select(GridZone).where(GridZone.city_id == city.id).order_by(GridZone.id.asc())
    if zone_id is not None:
        zone_stmt = zone_stmt.where(GridZone.id == zone_id)
    zones = list(db.scalars(zone_stmt).all())
    if not zones:
        raise ValueError(f"No zones found for city '{city.name}'.")

    override_map = {o.zone_id: o for o in (capacity_overrides or [])}

    # Get demand forecast for the matching horizon
    demand_res = run_demand_forecast(db, city_name=city.name, zone_id=zone_id, horizon=horizon)
    demand_points = demand_res.forecast_24h if horizon == "24h" else demand_res.forecast_7d

    # Map weather by timestamp for irradiance & wind_speed
    weather_rows = db.scalars(
        select(WeatherTimeSeries)
        .where(WeatherTimeSeries.city_id == city.id)
        .order_by(WeatherTimeSeries.timestamp.asc())
    ).all()
    weather_by_ts: dict[datetime, WeatherTimeSeries] = {w.timestamp: w for w in weather_rows}

    demand_by_zone_ts: dict[tuple[int, datetime], float] = {
        (pt.zone_id, pt.timestamp): pt.predicted_mw for pt in demand_points
    }
    ordered_timestamps = sorted({pt.timestamp for pt in demand_points})

    points: list[RenewablePointOut] = []
    zone_summaries: list[ZoneRenewableSummary] = []

    total_solar_cap = 0.0
    total_wind_cap = 0.0
    total_ren_mwh = 0.0
    total_dem_mwh = 0.0
    peak_ren_by_ts: dict[datetime, float] = {}

    for z in zones:
        ov = override_map.get(z.id)
        solar_cap = ov.solar_capacity_mw if ov else z.solar_capacity_mw
        wind_cap = ov.wind_capacity_mw if ov else z.wind_capacity_mw
        total_solar_cap += solar_cap
        total_wind_cap += wind_cap

        z_solar_mwh = 0.0
        z_wind_mwh = 0.0
        z_dem_mwh = 0.0
        z_peak_ren = 0.0
        _, panel_area_m2, _ = compute_solar_output_mw(solar_cap, 1000.0, 25.0)

        for ts in ordered_timestamps:
            w = weather_by_ts.get(ts)
            irr = w.solar_radiation_wm2 if w else 0.0
            wind_ms = w.wind_speed_ms if w else 1.5
            temp_c = w.temperature_c if w else 22.0

            solar_mw, _, derate = compute_solar_output_mw(solar_cap, irr, temp_c)
            wind_mw = compute_wind_output_mw(wind_cap, wind_ms)
            total_ren = round(solar_mw + wind_mw, 3)

            demand_mw = demand_by_zone_ts.get((z.id, ts), z.base_load_mw)
            net_load = round(demand_mw - total_ren, 3)
            curtailment = round(max(0.0, total_ren - demand_mw), 3)

            z_solar_mwh += solar_mw
            z_wind_mwh += wind_mw
            z_dem_mwh += demand_mw
            z_peak_ren = max(z_peak_ren, total_ren)
            peak_ren_by_ts[ts] = peak_ren_by_ts.get(ts, 0.0) + total_ren

            points.append(
                RenewablePointOut(
                    timestamp=ts,
                    zone_id=z.id,
                    zone_name=z.name,
                    irradiance_wm2=round(irr, 1),
                    wind_speed_ms=round(wind_ms, 2),
                    temperature_c=round(temp_c, 2),
                    solar_mw=solar_mw,
                    wind_mw=wind_mw,
                    total_renewable_mw=total_ren,
                    demand_mw=round(demand_mw, 2),
                    net_load_mw=net_load,
                    curtailment_mw=curtailment,
                    temp_derating_factor=derate,
                )
            )

        z_ren_mwh = z_solar_mwh + z_wind_mwh
        z_share = (z_ren_mwh / z_dem_mwh * 100.0) if z_dem_mwh > 0 else 0.0
        total_ren_mwh += z_ren_mwh
        total_dem_mwh += z_dem_mwh

        zone_summaries.append(
            ZoneRenewableSummary(
                zone_id=z.id,
                zone_name=z.name,
                zone_type=z.zone_type,
                solar_capacity_mw=round(solar_cap, 2),
                wind_capacity_mw=round(wind_cap, 2),
                panel_area_m2=panel_area_m2,
                panel_efficiency=PANEL_EFFICIENCY,
                total_solar_mwh=round(z_solar_mwh, 2),
                total_wind_mwh=round(z_wind_mwh, 2),
                total_renewable_mwh=round(z_ren_mwh, 2),
                total_demand_mwh=round(z_dem_mwh, 2),
                renewable_share_pct=round(z_share, 2),
                peak_renewable_mw=round(z_peak_ren, 2),
            )
        )

    overall_share = (total_ren_mwh / total_dem_mwh * 100.0) if total_dem_mwh > 0 else 0.0
    peak_ren_city = max(peak_ren_by_ts.values()) if peak_ren_by_ts else 0.0

    return RenewablesForecastResponse(
        city=city.name,
        horizon=horizon,
        total_solar_capacity_mw=round(total_solar_cap, 2),
        total_wind_capacity_mw=round(total_wind_cap, 2),
        total_renewable_mwh=round(total_ren_mwh, 2),
        total_demand_mwh=round(total_dem_mwh, 2),
        overall_renewable_share_pct=round(overall_share, 2),
        peak_renewable_mw=round(peak_ren_city, 2),
        zone_summaries=zone_summaries,
        points=points,
    )
