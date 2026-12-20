"""Multi-Objective Optimization Engine using SciPy HiGHS LP solver."""

from __future__ import annotations

import math
from datetime import datetime
from typing import Literal

import numpy as np
from scipy.optimize import linprog
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.data_layer import City, GridZone
from app.schemas.optimization import (
    OptimizationRequest,
    OptimizationResponse,
    OptimizationSummary,
    OptimizedBatteryDecision,
    OptimizedTimelinePoint,
    RankedRecommendation,
    ZoneExpansionDecision,
)
from app.services.renewable_generation import (
    compute_solar_output_mw,
    compute_wind_output_mw,
    run_renewables_forecast,
)
from app.services.scenario_simulation import (
    BASE_BATTERY_MWH,
    BATTERY_EFFICIENCY,
    CO2_TONS_PER_MWH,
    _tariff_usd_per_mwh,
)

# Capital expenditure assumptions (INR)
SOLAR_CAPEX_PER_MW = 72_250_000.0
WIND_CAPEX_PER_MW = 114_750_000.0
BATTERY_CAPEX_PER_MWH = 27_200_000.0
ASSET_LIFETIME_YEARS = 10.0


def run_optimization_engine(db: Session, req: OptimizationRequest) -> OptimizationResponse:
    """
    Solve a joint capacity-expansion, battery-sizing/dispatch, and flexible-load-shifting LP
    minimizing a weighted sum of electricity cost, peak load, CO2 emissions, and unmet demand.
    """
    city = db.scalar(select(City).where(City.name.ilike(req.city)))
    if city is None:
        raise ValueError(f"City '{req.city}' not found.")

    zone_stmt = select(GridZone).where(GridZone.city_id == city.id).order_by(GridZone.id.asc())
    if req.zone_id is not None:
        zone_stmt = zone_stmt.where(GridZone.id == req.zone_id)
    zones = list(db.scalars(zone_stmt).all())
    if not zones:
        raise ValueError(f"No zones found for city '{city.name}'.")

    ren_res = run_renewables_forecast(
        db, city_name=city.name, zone_id=req.zone_id, horizon=req.horizon
    )
    if not ren_res.points:
        raise ValueError("No forecast points available for optimization.")

    ordered_ts: list[datetime] = sorted({pt.timestamp for pt in ren_res.points})
    ts_to_idx = {ts: idx for idx, ts in enumerate(ordered_ts)}
    zone_to_idx = {z.id: idx for idx, z in enumerate(zones)}

    Z = len(zones)
    T = len(ordered_ts)
    total_grid_cap_mw = sum(z.grid_capacity_mw for z in zones)

    demand_zt = np.zeros((Z, T), dtype=np.float64)
    base_ren_zt = np.zeros((Z, T), dtype=np.float64)
    cf_solar_zt = np.zeros((Z, T), dtype=np.float64)
    cf_wind_zt = np.zeros((Z, T), dtype=np.float64)

    for pt in ren_res.points:
        zi = zone_to_idx[pt.zone_id]
        ti = ts_to_idx[pt.timestamp]
        demand_zt[zi, ti] = pt.demand_mw
        base_ren_zt[zi, ti] = pt.total_renewable_mw
        sol_1mw, _, _ = compute_solar_output_mw(1.0, pt.irradiance_wm2, pt.temperature_c)
        wind_1mw = compute_wind_output_mw(1.0, pt.wind_speed_ms)
        cf_solar_zt[zi, ti] = sol_1mw
        cf_wind_zt[zi, ti] = wind_1mw

    base_dem_t = demand_zt.sum(axis=0)
    base_ren_t = base_ren_zt.sum(axis=0)
    base_net_t = base_dem_t - base_ren_t

    tariffs_t = np.array([_tariff_usd_per_mwh(ts.hour) for ts in ordered_ts], dtype=np.float64)

    # Baseline (unoptimized) metrics for objective normalization & before/after comparison
    base_imp_t = np.maximum(0.0, base_net_t)
    base_unmet_t = np.maximum(0.0, base_imp_t - total_grid_cap_mw)
    baseline_cost_usd = float(np.sum(base_imp_t * tariffs_t))
    baseline_peak_mw = float(np.max(base_imp_t)) if T > 0 else 0.0
    baseline_co2_tons = float(np.sum(base_imp_t) * CO2_TONS_PER_MWH)
    baseline_unmet_mwh = float(np.sum(base_unmet_t))

    # Normalize user weights
    w_sum = req.weight_cost + req.weight_peak + req.weight_carbon + req.weight_unmet
    if w_sum <= 1e-9:
        w_cost, w_peak, w_carbon, w_unmet = 0.25, 0.25, 0.25, 0.25
    else:
        w_cost = req.weight_cost / w_sum
        w_peak = req.weight_peak / w_sum
        w_carbon = req.weight_carbon / w_sum
        w_unmet = req.weight_unmet / w_sum

    scale_cost = max(100.0, baseline_cost_usd)
    scale_peak = max(1.0, baseline_peak_mw)
    scale_co2 = max(1.0, baseline_co2_tons)
    scale_unmet = max(5.0, float(np.sum(base_dem_t)) * 0.05)

    # Variable layout
    idx_solar = 0
    idx_wind = idx_solar + Z
    idx_bat = idx_wind + Z
    idx_ch = idx_bat + 1
    idx_dis = idx_ch + T
    idx_soc = idx_dis + T
    idx_imp = idx_soc + T
    idx_surplus = idx_imp + T
    idx_unmet = idx_surplus + T
    idx_shift_out = idx_unmet + T
    idx_shift_in = idx_shift_out + Z * T
    idx_peak = idx_shift_in + Z * T
    n_vars = idx_peak + 1

    def v_so(zi: int, ti: int) -> int:
        return idx_shift_out + zi * T + ti

    def v_si(zi: int, ti: int) -> int:
        return idx_shift_in + zi * T + ti

    # Objective vector c
    c = np.zeros(n_vars, dtype=np.float64)
    amort_factor = (T / 8760.0) / ASSET_LIFETIME_YEARS

    for zi in range(Z):
        c[idx_solar + zi] = w_cost * (SOLAR_CAPEX_PER_MW * amort_factor / scale_cost)
        c[idx_wind + zi] = w_cost * (WIND_CAPEX_PER_MW * amort_factor / scale_cost)
    c[idx_bat] = w_cost * (BATTERY_CAPEX_PER_MWH * amort_factor / scale_cost)

    for ti in range(T):
        c[idx_imp + ti] = (
            w_cost * (tariffs_t[ti] / scale_cost)
            + w_carbon * (CO2_TONS_PER_MWH / scale_co2)
        )
        c[idx_unmet + ti] = w_unmet * (1.0 / scale_unmet) + 1e-4
        # Tiny cycling/shifting tie-breakers to avoid degenerate idle cycling
        c[idx_ch + ti] = 1e-6
        c[idx_dis + ti] = 1e-6

    for zi in range(Z):
        for ti in range(T):
            c[v_so(zi, ti)] = 1e-6
            c[v_si(zi, ti)] = 1e-6

    c[idx_peak] = w_peak * (1.0 / scale_peak)

    # Variable bounds
    flex_frac = req.flexible_load_pct / 100.0
    bounds: list[tuple[float, float | None]] = [(0.0, None)] * n_vars
    for zi in range(Z):
        bounds[idx_solar + zi] = (0.0, req.max_add_solar_per_zone_mw)
        bounds[idx_wind + zi] = (0.0, req.max_add_wind_per_zone_mw)
    bounds[idx_bat] = (0.0, req.max_add_battery_mwh)
    for ti in range(T):
        bounds[idx_imp + ti] = (0.0, total_grid_cap_mw)
    for zi in range(Z):
        for ti in range(T):
            bounds[v_so(zi, ti)] = (0.0, flex_frac * float(demand_zt[zi, ti]))
            bounds[v_si(zi, ti)] = (0.0, 0.35 * float(demand_zt[zi, ti]))
    bounds[idx_peak] = (0.0, total_grid_cap_mw)

    # Equality constraints: A_eq x = b_eq
    eq_rows: list[np.ndarray] = []
    eq_rhs: list[float] = []

    eta = math.sqrt(BATTERY_EFFICIENCY)

    # 1. Power balance for each hour t
    for ti in range(T):
        row = np.zeros(n_vars, dtype=np.float64)
        row[idx_imp + ti] = 1.0
        row[idx_surplus + ti] = -1.0
        row[idx_unmet + ti] = 1.0
        row[idx_ch + ti] = -1.0
        row[idx_dis + ti] = 1.0
        for zi in range(Z):
            row[idx_solar + zi] = cf_solar_zt[zi, ti]
            row[idx_wind + zi] = cf_wind_zt[zi, ti]
            row[v_so(zi, ti)] = 1.0
            row[v_si(zi, ti)] = -1.0
        eq_rows.append(row)
        eq_rhs.append(float(base_net_t[ti]))

    # 2. Battery SoC dynamics
    for ti in range(T):
        row = np.zeros(n_vars, dtype=np.float64)
        row[idx_soc + ti] = 1.0
        row[idx_ch + ti] = -eta
        row[idx_dis + ti] = 1.0 / eta
        if ti == 0:
            row[idx_bat] = -0.50
            eq_rows.append(row)
            eq_rhs.append(0.50 * BASE_BATTERY_MWH)
        else:
            row[idx_soc + ti - 1] = -1.0
            eq_rows.append(row)
            eq_rhs.append(0.0)

    # 3. Daily flexible load conservation per zone
    num_days = max(1, math.ceil(T / 24))
    for zi in range(Z):
        for d in range(num_days):
            t_start = d * 24
            t_end = min(T, (d + 1) * 24)
            row = np.zeros(n_vars, dtype=np.float64)
            for ti in range(t_start, t_end):
                row[v_si(zi, ti)] = 1.0
                row[v_so(zi, ti)] = -1.0
            eq_rows.append(row)
            eq_rhs.append(0.0)

    # Inequality constraints: A_ub x <= b_ub
    ub_rows: list[np.ndarray] = []
    ub_rhs: list[float] = []

    # 1. Budget constraint
    budget_row = np.zeros(n_vars, dtype=np.float64)
    for zi in range(Z):
        budget_row[idx_solar + zi] = SOLAR_CAPEX_PER_MW
        budget_row[idx_wind + zi] = WIND_CAPEX_PER_MW
    budget_row[idx_bat] = BATTERY_CAPEX_PER_MWH
    ub_rows.append(budget_row)
    ub_rhs.append(req.budget_usd)

    # 2. Battery C-rate, SoC bounds, and Peak load constraints
    for ti in range(T):
        # ch[t] - 0.25 * add_bat <= 0.25 * BASE_BATTERY_MWH
        r_ch = np.zeros(n_vars, dtype=np.float64)
        r_ch[idx_ch + ti] = 1.0
        r_ch[idx_bat] = -0.25
        ub_rows.append(r_ch)
        ub_rhs.append(0.25 * BASE_BATTERY_MWH)

        # dis[t] - 0.25 * add_bat <= 0.25 * BASE_BATTERY_MWH
        r_dis = np.zeros(n_vars, dtype=np.float64)
        r_dis[idx_dis + ti] = 1.0
        r_dis[idx_bat] = -0.25
        ub_rows.append(r_dis)
        ub_rhs.append(0.25 * BASE_BATTERY_MWH)

        # -soc[t] + 0.10 * add_bat <= -0.10 * BASE_BATTERY_MWH
        r_smin = np.zeros(n_vars, dtype=np.float64)
        r_smin[idx_soc + ti] = -1.0
        r_smin[idx_bat] = 0.10
        ub_rows.append(r_smin)
        ub_rhs.append(-0.10 * BASE_BATTERY_MWH)

        # soc[t] - 0.95 * add_bat <= 0.95 * BASE_BATTERY_MWH
        r_smax = np.zeros(n_vars, dtype=np.float64)
        r_smax[idx_soc + ti] = 1.0
        r_smax[idx_bat] = -0.95
        ub_rows.append(r_smax)
        ub_rhs.append(0.95 * BASE_BATTERY_MWH)

        # imp[t] - P_peak <= 0
        r_pk = np.zeros(n_vars, dtype=np.float64)
        r_pk[idx_imp + ti] = 1.0
        r_pk[idx_peak] = -1.0
        ub_rows.append(r_pk)
        ub_rhs.append(0.0)

    # End-of-horizon SoC >= 50%
    r_send = np.zeros(n_vars, dtype=np.float64)
    r_send[idx_soc + T - 1] = -1.0
    r_send[idx_bat] = 0.50
    ub_rows.append(r_send)
    ub_rhs.append(-0.50 * BASE_BATTERY_MWH)

    res = linprog(
        c=c,
        A_ub=np.asarray(ub_rows, dtype=np.float64),
        b_ub=np.asarray(ub_rhs, dtype=np.float64),
        A_eq=np.asarray(eq_rows, dtype=np.float64),
        b_eq=np.asarray(eq_rhs, dtype=np.float64),
        bounds=bounds,
        method="highs",
    )
    if not res.success:
        raise ValueError(f"Optimization failed to converge: {res.message}")

    x = res.x
    add_solar = [round(float(x[idx_solar + zi]), 2) for zi in range(Z)]
    add_wind = [round(float(x[idx_wind + zi]), 2) for zi in range(Z)]
    add_bat_mwh = round(float(x[idx_bat]), 2)
    total_bat_mwh = round(BASE_BATTERY_MWH + add_bat_mwh, 2)
    bat_rate_mw = round(0.25 * total_bat_mwh, 2)

    ch_t = np.array([float(x[idx_ch + ti]) for ti in range(T)])
    dis_t = np.array([float(x[idx_dis + ti]) for ti in range(T)])
    soc_t = np.array([float(x[idx_soc + ti]) for ti in range(T)])
    imp_t = np.array([float(x[idx_imp + ti]) for ti in range(T)])
    surplus_t = np.array([float(x[idx_surplus + ti]) for ti in range(T)])
    unmet_t = np.array([float(x[idx_unmet + ti]) for ti in range(T)])

    opt_cost_usd = float(np.sum(imp_t * tariffs_t))
    opt_peak_mw = float(x[idx_peak])
    opt_co2_tons = float(np.sum(imp_t) * CO2_TONS_PER_MWH)
    opt_unmet_mwh = float(np.sum(unmet_t))

    budget_used_usd = (
        sum(add_solar[zi] * SOLAR_CAPEX_PER_MW + add_wind[zi] * WIND_CAPEX_PER_MW for zi in range(Z))
        + add_bat_mwh * BATTERY_CAPEX_PER_MWH
    )

    def _pct_red(before: float, after: float) -> float:
        return round(((before - after) / before * 100.0) if before > 1e-6 else 0.0, 2)

    summary = OptimizationSummary(
        baseline_cost_usd=round(baseline_cost_usd, 2),
        optimized_cost_usd=round(opt_cost_usd, 2),
        cost_savings_usd=round(baseline_cost_usd - opt_cost_usd, 2),
        cost_savings_pct=_pct_red(baseline_cost_usd, opt_cost_usd),
        baseline_peak_mw=round(baseline_peak_mw, 2),
        optimized_peak_mw=round(opt_peak_mw, 2),
        peak_reduction_mw=round(baseline_peak_mw - opt_peak_mw, 2),
        peak_reduction_pct=_pct_red(baseline_peak_mw, opt_peak_mw),
        baseline_co2_tons=round(baseline_co2_tons, 2),
        optimized_co2_tons=round(opt_co2_tons, 2),
        co2_reduction_tons=round(baseline_co2_tons - opt_co2_tons, 2),
        co2_reduction_pct=_pct_red(baseline_co2_tons, opt_co2_tons),
        baseline_unmet_mwh=round(baseline_unmet_mwh, 2),
        optimized_unmet_mwh=round(opt_unmet_mwh, 2),
        budget_used_usd=round(budget_used_usd, 2),
        budget_usd=round(req.budget_usd, 2),
    )

    # Zone decisions & ranked recommendations
    zone_decisions: list[ZoneExpansionDecision] = []
    raw_recs: list[RankedRecommendation] = []
    annual_scale = 8760.0 / max(1, T)

    for zi, z in enumerate(zones):
        so_vals = [float(x[v_so(zi, ti)]) for ti in range(T)]
        si_vals = [float(x[v_si(zi, ti)]) for ti in range(T)]
        shifted_mwh = round(sum(so_vals), 2)
        from_hours = sorted({ordered_ts[ti].hour for ti in range(T) if so_vals[ti] > 0.1})
        to_hours = sorted({ordered_ts[ti].hour for ti in range(T) if si_vals[ti] > 0.1})

        zone_decisions.append(
            ZoneExpansionDecision(
                zone_id=z.id,
                zone_name=z.name,
                zone_type=z.zone_type,
                existing_solar_mw=z.solar_capacity_mw,
                add_solar_mw=add_solar[zi],
                existing_wind_mw=z.wind_capacity_mw,
                add_wind_mw=add_wind[zi],
                shifted_load_mwh=shifted_mwh,
                peak_hours_shifted_from=from_hours,
                off_peak_hours_shifted_to=to_hours,
            )
        )

        if add_solar[zi] >= 0.5:
            gen_mwh = float(np.sum(cf_solar_zt[zi, :] * add_solar[zi]))
            savings = float(np.sum(cf_solar_zt[zi, :] * add_solar[zi] * tariffs_t))
            co2_red = gen_mwh * CO2_TONS_PER_MWH
            capex = add_solar[zi] * SOLAR_CAPEX_PER_MW
            ann_sav = savings * annual_scale
            raw_recs.append(
                RankedRecommendation(
                    rank=0,
                    category="solar",
                    title=f"Install +{add_solar[zi]:.1f} MW Solar PV in {z.name}",
                    description=f"Generates {gen_mwh:.1f} MWh over the {req.horizon} horizon, offsetting daytime grid imports.",
                    zone_name=z.name,
                    expected_cost_savings_usd=round(savings, 2),
                    expected_co2_reduction_tons=round(co2_red, 2),
                    expected_peak_reduction_mw=round(float(np.max(cf_solar_zt[zi, :] * add_solar[zi])), 2),
                    capex_usd=round(capex, 2),
                    payback_years=round(capex / ann_sav, 1) if ann_sav > 1.0 else None,
                )
            )

        if add_wind[zi] >= 0.5:
            gen_mwh = float(np.sum(cf_wind_zt[zi, :] * add_wind[zi]))
            savings = float(np.sum(cf_wind_zt[zi, :] * add_wind[zi] * tariffs_t))
            co2_red = gen_mwh * CO2_TONS_PER_MWH
            capex = add_wind[zi] * WIND_CAPEX_PER_MW
            ann_sav = savings * annual_scale
            raw_recs.append(
                RankedRecommendation(
                    rank=0,
                    category="wind",
                    title=f"Install +{add_wind[zi]:.1f} MW Wind in {z.name}",
                    description=f"Generates {gen_mwh:.1f} MWh across day & evening hours in {z.name}.",
                    zone_name=z.name,
                    expected_cost_savings_usd=round(savings, 2),
                    expected_co2_reduction_tons=round(co2_red, 2),
                    expected_peak_reduction_mw=round(float(np.max(cf_wind_zt[zi, :] * add_wind[zi])), 2),
                    capex_usd=round(capex, 2),
                    payback_years=round(capex / ann_sav, 1) if ann_sav > 1.0 else None,
                )
            )

        if shifted_mwh >= 0.5:
            shift_savings = max(
                0.0,
                sum(so_vals[ti] * tariffs_t[ti] for ti in range(T))
                - sum(si_vals[ti] * tariffs_t[ti] for ti in range(T)),
            )
            peak_red = max(so_vals) if so_vals else 0.0
            raw_recs.append(
                RankedRecommendation(
                    rank=0,
                    category="load_shifting",
                    title=f"Shift {shifted_mwh:.1f} MWh Flexible Load in {z.name}",
                    description=(
                        f"Move flexible {z.zone_type} loads from peak hours "
                        f"({', '.join(f'{h:02d}:00' for h in from_hours[:4]) or 'peak'}) to off-peak hours."
                    ),
                    zone_name=z.name,
                    expected_cost_savings_usd=round(shift_savings, 2),
                    expected_co2_reduction_tons=0.0,
                    expected_peak_reduction_mw=round(peak_red, 2),
                    capex_usd=0.0,
                    payback_years=0.0,
                )
            )

    total_discharged = float(np.sum(dis_t))
    if add_bat_mwh >= 1.0 or total_discharged >= 1.0:
        bat_arb_savings = max(
            0.0,
            float(np.sum(dis_t * tariffs_t) - np.sum(ch_t * tariffs_t)),
        )
        bat_capex = add_bat_mwh * BATTERY_CAPEX_PER_MWH
        ann_bat_sav = bat_arb_savings * annual_scale
        raw_recs.append(
            RankedRecommendation(
                rank=0,
                category="battery",
                title=(
                    f"Expand BESS by +{add_bat_mwh:.1f} MWh ({total_bat_mwh:.1f} MWh total)"
                    if add_bat_mwh >= 1.0
                    else f"Optimize Dispatch of {total_bat_mwh:.1f} MWh Existing BESS"
                ),
                description=(
                    f"Discharges {total_discharged:.1f} MWh during peak tariff/load hours "
                    f"at up to {bat_rate_mw:.1f} MW."
                ),
                zone_name=None,
                expected_cost_savings_usd=round(bat_arb_savings, 2),
                expected_co2_reduction_tons=round(total_discharged * 0.05 * CO2_TONS_PER_MWH, 2),
                expected_peak_reduction_mw=round(float(np.max(dis_t)) if T > 0 else 0.0, 2),
                capex_usd=round(bat_capex, 2),
                payback_years=round(bat_capex / ann_bat_sav, 1) if (bat_capex > 0 and ann_bat_sav > 1.0) else 0.0,
            )
        )

    # Rank by composite expected value (cost savings + peak shaving value + CO2 value)
    raw_recs.sort(
        key=lambda r: (
            r.expected_cost_savings_usd
            + r.expected_peak_reduction_mw * 120.0
            + r.expected_co2_reduction_tons * 50.0
        ),
        reverse=True,
    )
    recommendations = [
        r.model_copy(update={"rank": idx + 1}) for idx, r in enumerate(raw_recs)
    ]

    timeline: list[OptimizedTimelinePoint] = []
    for ti, ts in enumerate(ordered_ts):
        opt_net = float(imp_t[ti] - surplus_t[ti])
        b_disp = float(ch_t[ti] - dis_t[ti])
        s_out = sum(float(x[v_so(zi, ti)]) for zi in range(Z))
        s_in = sum(float(x[v_si(zi, ti)]) for zi in range(Z))
        timeline.append(
            OptimizedTimelinePoint(
                timestamp=ts,
                baseline_net_load_mw=round(float(base_net_t[ti]), 2),
                optimized_net_load_mw=round(opt_net, 2),
                battery_dispatch_mw=round(b_disp, 2),
                soc_mwh=round(float(soc_t[ti]), 2),
                shifted_out_mw=round(s_out, 2),
                shifted_in_mw=round(s_in, 2),
                unmet_demand_mw=round(float(unmet_t[ti]), 2),
            )
        )

    return OptimizationResponse(
        city=city.name,
        horizon=req.horizon,
        solver_status="optimal",
        weights={
            "cost": round(w_cost, 3),
            "peak": round(w_peak, 3),
            "carbon": round(w_carbon, 3),
            "unmet": round(w_unmet, 3),
        },
        summary=summary,
        zone_decisions=zone_decisions,
        battery_decision=OptimizedBatteryDecision(
            base_capacity_mwh=BASE_BATTERY_MWH,
            added_capacity_mwh=add_bat_mwh,
            total_capacity_mwh=total_bat_mwh,
            power_rating_mw=bat_rate_mw,
            total_charged_mwh=round(float(np.sum(ch_t)), 2),
            total_discharged_mwh=round(total_discharged, 2),
        ),
        recommendations=recommendations,
        timeline=timeline,
    )
