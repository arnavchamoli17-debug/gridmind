"""Grid Stress Analysis service: net load, surplus/deficit/overload flags, and 0-100 stress score."""

from __future__ import annotations

import json
from typing import Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.data_layer import City, GridZone
from app.schemas.grid_stress import (
    GridStressPointOut,
    GridStressResponse,
    StressStatus,
    ZoneStressSummary,
)
from app.services.renewable_generation import run_renewables_forecast


def compute_stress_score(net_load_mw: float, grid_capacity_mw: float) -> tuple[float, StressStatus]:
    """
    Compute a 0-100 grid stress score and status flag from net load vs. grid capacity.
    - net_load < 0: surplus (mild reverse-flow stress up to 40)
    - 0 <= loading <= 70%: normal (0-42)
    - 70% < loading <= 100%: elevated (42-84)
    - loading > 100%: peak_overload (84-100)
    """
    cap = max(1.0, grid_capacity_mw)
    if net_load_mw < 0.0:
        reverse_ratio = abs(net_load_mw) / cap
        score = min(40.0, reverse_ratio * 50.0)
        return round(score, 2), "surplus"

    loading_pct = (net_load_mw / cap) * 100.0
    if loading_pct <= 70.0:
        score = loading_pct * 0.6
        status: StressStatus = "normal"
    elif loading_pct <= 100.0:
        score = 42.0 + (loading_pct - 70.0) * 1.4
        status = "elevated"
    else:
        score = min(100.0, 84.0 + (loading_pct - 100.0) * 0.8)
        status = "peak_overload"

    return round(score, 2), status


def _risk_tier(max_score: float) -> Literal["low", "moderate", "high", "critical"]:
    if max_score >= 84.0:
        return "critical"
    if max_score >= 65.0:
        return "high"
    if max_score >= 42.0:
        return "moderate"
    return "low"


def run_grid_stress_analysis(
    db: Session,
    city_name: str = "Dehradun",
    zone_id: int | None = None,
    horizon: Literal["24h", "7d"] = "24h",
) -> GridStressResponse:
    """Compute hourly net load, surplus/deficit/overload flags, and 0-100 stress scores per zone."""
    city = db.scalar(select(City).where(City.name.ilike(city_name)))
    if city is None:
        raise ValueError(f"City '{city_name}' not found.")

    zone_stmt = select(GridZone).where(GridZone.city_id == city.id).order_by(GridZone.id.asc())
    if zone_id is not None:
        zone_stmt = zone_stmt.where(GridZone.id == zone_id)
    zones = list(db.scalars(zone_stmt).all())
    if not zones:
        raise ValueError(f"No zones found for city '{city.name}'.")

    zone_map = {z.id: z for z in zones}
    ren_res = run_renewables_forecast(db, city_name=city.name, zone_id=zone_id, horizon=horizon)

    points: list[GridStressPointOut] = []
    by_zone: dict[int, list[GridStressPointOut]] = {z.id: [] for z in zones}

    for pt in ren_res.points:
        z = zone_map[pt.zone_id]
        cap = z.grid_capacity_mw
        net_load = round(pt.demand_mw - pt.total_renewable_mw, 3)
        loading_pct = round((max(0.0, net_load) / max(1.0, cap)) * 100.0, 2)
        is_surplus = net_load < 0.0
        is_deficit = net_load > 0.0
        is_overload = net_load > cap
        score, status = compute_stress_score(net_load, cap)

        out_pt = GridStressPointOut(
            timestamp=pt.timestamp,
            zone_id=pt.zone_id,
            zone_name=pt.zone_name,
            demand_mw=pt.demand_mw,
            renewable_mw=pt.total_renewable_mw,
            net_load_mw=net_load,
            grid_capacity_mw=cap,
            loading_pct=loading_pct,
            is_surplus=is_surplus,
            is_deficit=is_deficit,
            is_peak_overload=is_overload,
            status=status,
            stress_score=score,
        )
        points.append(out_pt)
        by_zone[pt.zone_id].append(out_pt)

    zone_summaries: list[ZoneStressSummary] = []
    total_overload = 0
    total_surplus = 0
    total_deficit = 0

    for z in zones:
        z_pts = by_zone[z.id]
        net_loads = [p.net_load_mw for p in z_pts] or [0.0]
        scores = [p.stress_score for p in z_pts] or [0.0]
        surplus_h = sum(1 for p in z_pts if p.is_surplus)
        deficit_h = sum(1 for p in z_pts if p.is_deficit)
        overload_h = sum(1 for p in z_pts if p.is_peak_overload)
        max_sc = max(scores)

        total_overload += overload_h
        total_surplus += surplus_h
        total_deficit += deficit_h

        zone_summaries.append(
            ZoneStressSummary(
                zone_id=z.id,
                zone_name=z.name,
                zone_type=z.zone_type,
                lat=z.lat,
                lng=z.lng,
                polygon=json.loads(z.polygon_json or "[]"),
                grid_capacity_mw=z.grid_capacity_mw,
                avg_net_load_mw=round(sum(net_loads) / len(net_loads), 2),
                peak_net_load_mw=round(max(net_loads), 2),
                min_net_load_mw=round(min(net_loads), 2),
                avg_stress_score=round(sum(scores) / len(scores), 2),
                max_stress_score=round(max_sc, 2),
                surplus_hours=surplus_h,
                deficit_hours=deficit_h,
                overload_hours=overload_h,
                risk_tier=_risk_tier(max_sc),
            )
        )

    city_avg = (
        sum(z.avg_stress_score for z in zone_summaries) / len(zone_summaries)
        if zone_summaries
        else 0.0
    )
    city_max = max((z.max_stress_score for z in zone_summaries), default=0.0)

    return GridStressResponse(
        city=city.name,
        horizon=horizon,
        city_avg_stress_score=round(city_avg, 2),
        city_max_stress_score=round(city_max, 2),
        total_overload_hours=total_overload,
        total_surplus_hours=total_surplus,
        total_deficit_hours=total_deficit,
        zone_summaries=zone_summaries,
        points=points,
    )
