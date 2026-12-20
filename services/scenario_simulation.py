"""Digital Twin Scenario Simulator: perturbs weather/demand/assets and re-runs forecast, renewables, battery, and stress."""

from __future__ import annotations

import math
import threading
from datetime import datetime, timedelta

import numpy as np
from sklearn.ensemble import HistGradientBoostingRegressor
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.data_layer import (
    City,
    ConsumptionTimeSeries,
    GridZone,
    WeatherTimeSeries,
)
from app.schemas.simulation import (
    ScenarioDelta,
    ScenarioMetrics,
    ScenarioRequest,
    ScenarioTimelinePoint,
    SimulationResponse,
)
from app.services.demand_forecasting import _ZONE_TYPE_MAP, _build_feature_row
from app.services.grid_stress_analysis import compute_stress_score
from app.services.renewable_generation import compute_solar_output_mw, compute_wind_output_mw

# Grid economics & emissions constants (India / Uttarakhand grid mix)
CO2_TONS_PER_MWH = 0.71
BASE_BATTERY_MWH = 60.0
BASE_BATTERY_RATE_MW = 15.0
BATTERY_EFFICIENCY = 0.90

_SIM_LOCK = threading.Lock()
_SIM_MODEL_CACHE: dict[tuple, tuple[HistGradientBoostingRegressor, list[WeatherTimeSeries], datetime]] = {}

# Hourly EV charging shape (concentrated 18:00 - 23:00 residential/workplace return)
_EV_HOURLY_WEIGHTS: list[float] = [
    0.25, 0.15, 0.10, 0.08, 0.08, 0.10, 0.18, 0.30, 0.45, 0.40, 0.35, 0.30,
    0.30, 0.32, 0.35, 0.42, 0.58, 0.85, 1.25, 1.55, 1.65, 1.45, 1.05, 0.55,
]


def _tariff_usd_per_mwh(hour: int) -> float:
    """Time-of-Use tariff (INR/MWh): peak 18-22, mid-peak 8-17, off-peak 23-7."""
    if 18 <= hour <= 22:
        return 12325.0
    if 8 <= hour <= 17:
        return 8075.0
    return 5525.0


def _simulate_battery_pass(
    ordered_ts: list[datetime],
    net_by_ts: dict[datetime, float],
    cap_by_ts: dict[datetime, float],
    capacity_mwh: float,
    rate_mw: float,
) -> tuple[dict[datetime, float], dict[datetime, float]]:
    """Run battery dispatch (charge on surplus/valley, discharge on peaks) and return post-BESS net load & stress."""
    eta = math.sqrt(BATTERY_EFFICIENCY)
    min_soc = 0.10 * capacity_mwh
    max_soc = 0.95 * capacity_mwh
    soc = 0.50 * capacity_mwh

    nets = [net_by_ts[t] for t in ordered_ts]
    total_cap = cap_by_ts[ordered_ts[0]] if ordered_ts else 100.0
    sorted_nets = sorted(nets)
    p75 = sorted_nets[int(0.75 * (len(sorted_nets) - 1))] if sorted_nets else 0.0
    peak_thresh = min(0.82 * total_cap, max(0.65 * total_cap, p75))
    valley_thresh = 0.55 * total_cap

    post_net: dict[datetime, float] = {}
    post_stress: dict[datetime, float] = {}

    for ts in ordered_ts:
        net = net_by_ts[ts]
        cap = cap_by_ts[ts]
        b_mw = 0.0

        if net < 0.0:
            charge_mw = min(abs(net), rate_mw, max(0.0, max_soc - soc) / eta)
            if charge_mw > 0.05:
                soc += charge_mw * eta
                b_mw = charge_mw
        elif net > peak_thresh:
            discharge_mw = min(net - peak_thresh, rate_mw, max(0.0, soc - min_soc) * eta)
            if discharge_mw > 0.05:
                soc -= discharge_mw / eta
                b_mw = -discharge_mw
        elif net < valley_thresh and soc < 0.70 * capacity_mwh:
            charge_mw = min(0.5 * rate_mw, valley_thresh - net, max(0.0, 0.70 * capacity_mwh - soc) / eta)
            if charge_mw > 0.05:
                soc += charge_mw * eta
                b_mw = charge_mw

        after = net + b_mw
        post_net[ts] = after
        sc, _ = compute_stress_score(after, cap)
        post_stress[ts] = sc

    return post_net, post_stress


def run_scenario_simulation(db: Session, req: ScenarioRequest) -> SimulationResponse:
    """Re-run demand forecast, renewables, battery dispatch, and grid stress for baseline vs. scenario."""
    city = db.scalar(select(City).where(City.name.ilike(req.city)))
    if city is None:
        raise ValueError(f"City '{req.city}' not found.")

    zone_stmt = select(GridZone).where(GridZone.city_id == city.id).order_by(GridZone.id.asc())
    if req.zone_id is not None:
        zone_stmt = zone_stmt.where(GridZone.id == req.zone_id)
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
        raise ValueError("Insufficient historical consumption data to run simulation.")

    cache_key = (city.id, tuple(zone_ids), int(cons_count), max_cons_ts)
    with _SIM_LOCK:
        cached = _SIM_MODEL_CACHE.get(cache_key)
        if cached is not None:
            model, forecast_weather_all, max_hist_ts = cached
            weather_rows = forecast_weather_all
        else:
            weather_rows = list(
                db.scalars(
                    select(WeatherTimeSeries)
                    .where(WeatherTimeSeries.city_id == city.id)
                    .order_by(WeatherTimeSeries.timestamp.asc())
                ).all()
            )
            weather_by_ts = {w.timestamp: w for w in weather_rows}
            forecast_weather_all = sorted([w for w in weather_rows if w.is_forecast], key=lambda w: w.timestamp)

            cons_rows = db.scalars(
                select(ConsumptionTimeSeries)
                .where(ConsumptionTimeSeries.zone_id.in_(zone_ids))
                .order_by(ConsumptionTimeSeries.timestamp.asc())
            ).all()

            X_train, y_train = [], []
            max_hist_ts = cons_rows[-1].timestamp
            for c in cons_rows:
                z = zone_by_id[c.zone_id]
                w = weather_by_ts.get(c.timestamp)
                X_train.append(
                    _build_feature_row(
                        ts=c.timestamp,
                        temperature_c=w.temperature_c if w else c.temperature_c,
                        humidity_pct=w.humidity_pct if w else 60.0,
                        zone_type_code=_ZONE_TYPE_MAP.get(z.zone_type, 0),
                        base_load_mw=z.base_load_mw,
                    )
                )
                y_train.append(c.load_mw)

            model = HistGradientBoostingRegressor(
                max_iter=150,
                learning_rate=0.07,
                max_depth=6,
                min_samples_leaf=20,
                categorical_features=[6],
                random_state=42,
            )
            model.fit(np.asarray(X_train, dtype=np.float64), np.asarray(y_train, dtype=np.float64))
            _SIM_MODEL_CACHE[cache_key] = (model, forecast_weather_all, max_hist_ts)

    forecast_weather = list(forecast_weather_all)

    horizon_hours = 24 if req.horizon == "24h" else 168
    if not forecast_weather:
        hist_tail = [w for w in weather_rows if not w.is_forecast][-horizon_hours:]
        forecast_weather = [
            WeatherTimeSeries(
                city_id=city.id,
                timestamp=max_hist_ts + timedelta(hours=i + 1),
                is_forecast=True,
                temperature_c=w.temperature_c,
                humidity_pct=w.humidity_pct,
                solar_radiation_wm2=w.solar_radiation_wm2,
                wind_speed_ms=w.wind_speed_ms,
                source="fallback",
            )
            for i, w in enumerate(hist_tail)
        ]
    forecast_weather = forecast_weather[:horizon_hours]
    ordered_ts = [w.timestamp for w in forecast_weather]

    # 2. Compute active scenario perturbations
    temp_delta = req.temperature_delta_c
    if req.heatwave:
        temp_delta += 8.0
    if req.cold_wave:
        temp_delta -= 8.0

    irradiance_factor = 0.30 if req.cloudy_week else 1.0
    demand_mult = 1.0 + (req.demand_growth_pct / 100.0)
    extra_solar_per_zone = req.new_solar_farm_mw / len(zones)

    active_labels: list[str] = []
    if req.heatwave:
        active_labels.append("Heatwave (+8°C)")
    if req.cold_wave:
        active_labels.append("Cold Wave (-8°C)")
    if req.temperature_delta_c != 0.0:
        active_labels.append(f"Temp Delta ({req.temperature_delta_c:+.1f}°C)")
    if req.cloudy_week:
        active_labels.append("Cloudy Week (-70% Solar)")
    if req.demand_growth_pct != 0.0:
        active_labels.append(f"Demand Growth ({req.demand_growth_pct:+.0f}%)")
    if req.new_solar_farm_mw > 0.0:
        active_labels.append(f"New Solar Farm (+{req.new_solar_farm_mw:.0f} MW)")
    if req.added_battery_mwh > 0.0:
        active_labels.append(f"Added Battery (+{req.added_battery_mwh:.0f} MWh)")
    if req.ev_adoption_pct > 0.0:
        active_labels.append(f"EV Adoption (+{req.ev_adoption_pct:.0f}%)")
    if not active_labels:
        active_labels.append("Baseline (No Perturbation)")

    # 3. Evaluate Baseline vs Scenario across zones & timestamps
    base_dem_ts: dict[datetime, float] = {t: 0.0 for t in ordered_ts}
    scen_dem_ts: dict[datetime, float] = {t: 0.0 for t in ordered_ts}
    base_ren_ts: dict[datetime, float] = {t: 0.0 for t in ordered_ts}
    scen_ren_ts: dict[datetime, float] = {t: 0.0 for t in ordered_ts}
    cap_ts: dict[datetime, float] = {t: 0.0 for t in ordered_ts}

    for z in zones:
        z_code = _ZONE_TYPE_MAP.get(z.zone_type, 0)
        base_X = np.asarray(
            [_build_feature_row(w.timestamp, w.temperature_c, w.humidity_pct, z_code, z.base_load_mw) for w in forecast_weather],
            dtype=np.float64,
        )
        scen_X = np.asarray(
            [_build_feature_row(w.timestamp, w.temperature_c + temp_delta, w.humidity_pct, z_code, z.base_load_mw) for w in forecast_weather],
            dtype=np.float64,
        )

        base_preds = np.maximum(0.5, model.predict(base_X))
        scen_preds = np.maximum(0.5, model.predict(scen_X))

        for w, b_dem, s_dem in zip(forecast_weather, base_preds, scen_preds):
            ts = w.timestamp
            # EV charging load scales with zone base load & EV adoption %
            ev_mw = z.base_load_mw * (req.ev_adoption_pct / 100.0) * 0.28 * _EV_HOURLY_WEIGHTS[ts.hour]
            s_dem_adj = float(s_dem) * demand_mult + ev_mw

            b_sol, _, _ = compute_solar_output_mw(z.solar_capacity_mw, w.solar_radiation_wm2, w.temperature_c)
            b_wind = compute_wind_output_mw(z.wind_capacity_mw, w.wind_speed_ms)

            s_sol, _, _ = compute_solar_output_mw(
                z.solar_capacity_mw + extra_solar_per_zone,
                w.solar_radiation_wm2 * irradiance_factor,
                w.temperature_c + temp_delta,
            )
            s_wind = compute_wind_output_mw(z.wind_capacity_mw, w.wind_speed_ms)

            base_dem_ts[ts] += float(b_dem)
            scen_dem_ts[ts] += s_dem_adj
            base_ren_ts[ts] += b_sol + b_wind
            scen_ren_ts[ts] += s_sol + s_wind
            cap_ts[ts] += z.grid_capacity_mw

    base_raw_net = {t: base_dem_ts[t] - base_ren_ts[t] for t in ordered_ts}
    scen_raw_net = {t: scen_dem_ts[t] - scen_ren_ts[t] for t in ordered_ts}

    base_net, base_stress = _simulate_battery_pass(
        ordered_ts, base_raw_net, cap_ts, BASE_BATTERY_MWH, BASE_BATTERY_RATE_MW
    )
    scen_bat_mwh = BASE_BATTERY_MWH + req.added_battery_mwh
    scen_bat_mw = BASE_BATTERY_RATE_MW + (req.added_battery_mwh * 0.25)
    scen_net, scen_stress = _simulate_battery_pass(
        ordered_ts, scen_raw_net, cap_ts, scen_bat_mwh, scen_bat_mw
    )

    def _summarize(
        dem_map: dict[datetime, float],
        ren_map: dict[datetime, float],
        net_map: dict[datetime, float],
        stress_map: dict[datetime, float],
    ) -> ScenarioMetrics:
        deficit_h = sum(1 for t in ordered_ts if net_map[t] > 0.0)
        overload_h = sum(1 for t in ordered_ts if net_map[t] > cap_ts[t])
        cost_usd = sum(max(0.0, net_map[t]) * _tariff_usd_per_mwh(t.hour) for t in ordered_ts)
        co2_tons = sum(max(0.0, net_map[t]) * CO2_TONS_PER_MWH for t in ordered_ts)
        stress_vals = [stress_map[t] for t in ordered_ts]
        return ScenarioMetrics(
            peak_load_mw=round(max(net_map[t] for t in ordered_ts), 2),
            total_demand_mwh=round(sum(dem_map[t] for t in ordered_ts), 2),
            total_renewable_mwh=round(sum(ren_map[t] for t in ordered_ts), 2),
            deficit_hours=deficit_h,
            overload_hours=overload_h,
            avg_stress_score=round(sum(stress_vals) / len(stress_vals), 2),
            max_stress_score=round(max(stress_vals), 2),
            estimated_cost_usd=round(cost_usd, 2),
            co2_emissions_tons=round(co2_tons, 2),
        )

    base_metrics = _summarize(base_dem_ts, base_ren_ts, base_net, base_stress)
    scen_metrics = _summarize(scen_dem_ts, scen_ren_ts, scen_net, scen_stress)

    def _pct(after: float, before: float) -> float:
        return round(((after - before) / before * 100.0) if abs(before) > 1e-6 else 0.0, 2)

    delta = ScenarioDelta(
        peak_load_mw=round(scen_metrics.peak_load_mw - base_metrics.peak_load_mw, 2),
        peak_load_pct=_pct(scen_metrics.peak_load_mw, base_metrics.peak_load_mw),
        deficit_hours=scen_metrics.deficit_hours - base_metrics.deficit_hours,
        overload_hours=scen_metrics.overload_hours - base_metrics.overload_hours,
        avg_stress_score=round(scen_metrics.avg_stress_score - base_metrics.avg_stress_score, 2),
        estimated_cost_usd=round(scen_metrics.estimated_cost_usd - base_metrics.estimated_cost_usd, 2),
        cost_pct=_pct(scen_metrics.estimated_cost_usd, base_metrics.estimated_cost_usd),
        co2_emissions_tons=round(scen_metrics.co2_emissions_tons - base_metrics.co2_emissions_tons, 2),
        co2_pct=_pct(scen_metrics.co2_emissions_tons, base_metrics.co2_emissions_tons),
    )

    timeline = [
        ScenarioTimelinePoint(
            timestamp=t,
            baseline_demand_mw=round(base_dem_ts[t], 2),
            scenario_demand_mw=round(scen_dem_ts[t], 2),
            baseline_renewable_mw=round(base_ren_ts[t], 2),
            scenario_renewable_mw=round(scen_ren_ts[t], 2),
            baseline_net_load_mw=round(base_net[t], 2),
            scenario_net_load_mw=round(scen_net[t], 2),
            baseline_stress=base_stress[t],
            scenario_stress=scen_stress[t],
        )
        for t in ordered_ts
    ]

    return SimulationResponse(
        city=city.name,
        horizon=req.horizon,
        active_scenarios=active_labels,
        baseline=base_metrics,
        scenario=scen_metrics,
        delta=delta,
        timeline=timeline,
    )
