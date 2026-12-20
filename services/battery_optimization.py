"""Battery Energy Storage System (BESS) simulation: charge on surplus, discharge at peaks."""

from __future__ import annotations

import math
from datetime import datetime
from typing import Literal

from sqlalchemy.orm import Session

from app.schemas.battery import BatteryPointOut, BatterySimulationResponse
from app.services.grid_stress_analysis import compute_stress_score, run_grid_stress_analysis


def run_battery_simulation(
    db: Session,
    city_name: str = "Dehradun",
    zone_id: int | None = None,
    horizon: Literal["24h", "7d"] = "24h",
    capacity_mwh: float = 60.0,
    charge_rate_mw: float = 15.0,
    discharge_rate_mw: float = 15.0,
    efficiency: float = 0.90,
    initial_soc_pct: float = 50.0,
) -> BatterySimulationResponse:
    """
    Simulate a grid-scale battery with capacity, charge/discharge rate, and round-trip efficiency.
    Charges on renewable surplus (or low-load off-peak valleys) and discharges during peak demand.
    """
    stress_res = run_grid_stress_analysis(db, city_name=city_name, zone_id=zone_id, horizon=horizon)

    # Aggregate net load & grid capacity across selected zone(s) by timestamp
    by_ts: dict[datetime, dict[str, float]] = {}
    for pt in stress_res.points:
        cur = by_ts.setdefault(pt.timestamp, {"net": 0.0, "cap": 0.0})
        cur["net"] += pt.net_load_mw
        cur["cap"] += pt.grid_capacity_mw

    ordered_ts = sorted(by_ts.keys())
    if not ordered_ts:
        raise ValueError("No forecast points available for battery simulation.")

    eta_one_way = math.sqrt(efficiency)
    min_soc_mwh = 0.10 * capacity_mwh
    max_soc_mwh = 0.95 * capacity_mwh
    soc_mwh = min(max_soc_mwh, max(min_soc_mwh, (initial_soc_pct / 100.0) * capacity_mwh))

    net_values = [by_ts[t]["net"] for t in ordered_ts]
    total_cap = by_ts[ordered_ts[0]]["cap"]
    # Dynamic peak threshold: min(82% of grid capacity, 85th percentile of net load)
    sorted_nets = sorted(net_values)
    p80_net = sorted_nets[int(0.75 * (len(sorted_nets) - 1))]
    peak_threshold = min(0.82 * total_cap, max(0.65 * total_cap, p80_net))
    valley_threshold = 0.55 * total_cap

    points: list[BatteryPointOut] = []
    total_charged = 0.0
    total_discharged = 0.0
    overload_before = 0
    overload_after = 0
    stress_before_list: list[float] = []
    stress_after_list: list[float] = []

    for ts in ordered_ts:
        net_before = by_ts[ts]["net"]
        cap = by_ts[ts]["cap"]

        stress_b, _ = compute_stress_score(net_before, cap)
        stress_before_list.append(stress_b)
        if net_before > cap:
            overload_before += 1

        action: Literal["charge", "discharge", "idle"] = "idle"
        battery_mw = 0.0  # + = charge, - = discharge

        if net_before < 0.0:
            # Renewable surplus: charge as much surplus as possible
            headroom_mwh = max(0.0, max_soc_mwh - soc_mwh)
            max_grid_charge = headroom_mwh / eta_one_way
            charge_mw = min(abs(net_before), charge_rate_mw, max_grid_charge)
            if charge_mw > 0.05:
                soc_mwh += charge_mw * eta_one_way
                battery_mw = charge_mw
                total_charged += charge_mw
                action = "charge"
        elif net_before > peak_threshold:
            # Peak shaving / overload mitigation: discharge
            available_mwh = max(0.0, soc_mwh - min_soc_mwh)
            max_grid_discharge = available_mwh * eta_one_way
            needed_mw = net_before - peak_threshold
            discharge_mw = min(needed_mw, discharge_rate_mw, max_grid_discharge)
            if discharge_mw > 0.05:
                soc_mwh -= discharge_mw / eta_one_way
                battery_mw = -discharge_mw
                total_discharged += discharge_mw
                action = "discharge"
        elif net_before < valley_threshold and soc_mwh < 0.70 * capacity_mwh:
            # Off-peak valley pre-charging so BESS has energy for evening peak
            headroom_mwh = max(0.0, 0.70 * capacity_mwh - soc_mwh)
            max_grid_charge = headroom_mwh / eta_one_way
            charge_mw = min(0.5 * charge_rate_mw, valley_threshold - net_before, max_grid_charge)
            if charge_mw > 0.05:
                soc_mwh += charge_mw * eta_one_way
                battery_mw = charge_mw
                total_charged += charge_mw
                action = "charge"

        net_after = net_before + battery_mw
        stress_a, _ = compute_stress_score(net_after, cap)
        stress_after_list.append(stress_a)
        if net_after > cap:
            overload_after += 1

        points.append(
            BatteryPointOut(
                timestamp=ts,
                net_load_before_mw=round(net_before, 2),
                net_load_after_mw=round(net_after, 2),
                battery_power_mw=round(battery_mw, 2),
                action=action,
                soc_pct=round((soc_mwh / capacity_mwh) * 100.0, 1),
                soc_mwh=round(soc_mwh, 2),
                stress_before=stress_b,
                stress_after=stress_a,
            )
        )

    peak_before = max(p.net_load_before_mw for p in points)
    peak_after = max(p.net_load_after_mw for p in points)

    return BatterySimulationResponse(
        city=stress_res.city,
        horizon=horizon,
        capacity_mwh=round(capacity_mwh, 2),
        charge_rate_mw=round(charge_rate_mw, 2),
        discharge_rate_mw=round(discharge_rate_mw, 2),
        efficiency=round(efficiency, 3),
        peak_before_mw=round(peak_before, 2),
        peak_after_mw=round(peak_after, 2),
        peak_shaving_mw=round(peak_before - peak_after, 2),
        total_charged_mwh=round(total_charged, 2),
        total_discharged_mwh=round(total_discharged, 2),
        overload_hours_before=overload_before,
        overload_hours_after=overload_after,
        avg_stress_before=round(sum(stress_before_list) / len(stress_before_list), 2),
        avg_stress_after=round(sum(stress_after_list) / len(stress_after_list), 2),
        points=points,
    )
