"""LLM-powered plain-English explanation service for city planners."""

from __future__ import annotations

import json
import os
from typing import Any

import httpx

from app.config import settings
from app.schemas.explain import ExplainAction, ExplainRequest, ExplainResponse


def _build_prompt(req: ExplainRequest) -> str:
    sim = req.simulation
    opt = req.optimization
    top_recs = [
        {
            "rank": r.rank,
            "category": r.category,
            "title": r.title,
            "cost_savings_usd": r.expected_cost_savings_usd,
            "co2_reduction_tons": r.expected_co2_reduction_tons,
            "peak_reduction_mw": r.expected_peak_reduction_mw,
            "capex_usd": r.capex_usd,
            "payback_years": r.payback_years,
        }
        for r in opt.recommendations[:5]
    ]
    payload = {
        "city": req.city,
        "horizon": req.horizon,
        "active_scenarios": sim.active_scenarios,
        "simulation_baseline": sim.baseline.model_dump(),
        "simulation_scenario": sim.scenario.model_dump(),
        "simulation_delta": sim.delta.model_dump(),
        "optimization_summary": opt.summary.model_dump(),
        "battery_decision": opt.battery_decision.model_dump(),
        "top_recommendations": top_recs,
    }
    return (
        "You are an urban energy planning advisor writing for non-technical city planners in India (currency is INR ₹).\n"
        "Given the following grid simulation and optimization JSON, return a strict JSON object with:\n"
        '- "executive_summary": 2-3 clear sentences explaining what happens under the selected scenario '
        "and how the optimized plan improves peak load, deficit hours, cost, and CO2.\n"
        '- "top_actions": array of up to 3 objects, each with "rank" (1..3), "action" (short title), '
        '"why" (1-2 plain-English sentences explaining why this action helps), and "expected_impact" '
        '(concise string with savings/CO2/MW).\n'
        '- "planner_notes": 1-2 sentences on grid reliability, budget, or implementation sequencing.\n\n'
        f"Data:\n{json.dumps(payload)}"
    )


def _fmt_inr(amount: float) -> str:
    """Format INR amount into readable Crore / Lakh / Rupee strings."""
    abs_amt = abs(amount)
    sign = "-" if amount < 0 else ""
    if abs_amt >= 10_000_000:
        return f"{sign}₹{abs_amt / 10_000_000:.2f} Cr"
    if abs_amt >= 100_000:
        return f"{sign}₹{abs_amt / 100_000:.2f} Lakh"
    return f"{sign}₹{abs_amt:,.0f}"


def _fallback_explanation(req: ExplainRequest, reason: str = "no-api-key") -> ExplainResponse:
    sim = req.simulation
    opt = req.optimization
    is_baseline = sim.active_scenarios == ["Baseline (No Perturbation)"]
    scenario_phrase = (
        "normal weather and demand conditions"
        if is_baseline
        else " + ".join(sim.active_scenarios)
    )
    horizon_label = "next 24 hours" if req.horizon == "24h" else "next 7 days"

    if is_baseline:
        situation = (
            f"Under {scenario_phrase} over the {horizon_label} in {req.city}, "
            f"peak grid demand reaches {sim.scenario.peak_load_mw} MW, costing {_fmt_inr(sim.scenario.estimated_cost_usd)} "
            f"and producing {sim.scenario.co2_emissions_tons:,.0f} tons of CO₂."
        )
    else:
        direction = "rises" if sim.delta.peak_load_mw >= 0 else "drops"
        situation = (
            f"During {scenario_phrase} over the {horizon_label} in {req.city}, "
            f"peak demand {direction} from {sim.baseline.peak_load_mw} MW to {sim.scenario.peak_load_mw} MW "
            f"({sim.delta.peak_load_pct:+.1f}%), with an estimated electricity cost of {_fmt_inr(sim.scenario.estimated_cost_usd)} "
            f"and {sim.scenario.co2_emissions_tons:,.0f} tons of CO₂."
        )

    exec_summary = (
        f"{situation} Following the recommended plan below saves {_fmt_inr(opt.summary.cost_savings_usd)} "
        f"({opt.summary.cost_savings_pct:.1f}% lower cost), cuts peak strain by {opt.summary.peak_reduction_mw} MW "
        f"({opt.summary.peak_reduction_pct:.1f}%), and prevents {opt.summary.co2_reduction_tons:,.1f} tons of CO₂ emissions."
    )

    actions: list[ExplainAction] = []
    for idx, rec in enumerate(opt.recommendations[:3], start=1):
        if rec.category == "solar":
            why = (
                f"Produces clean daytime electricity right inside {rec.zone_name or req.city}, "
                "so the city buys less expensive power from the main grid."
            )
        elif rec.category == "wind":
            why = (
                f"Generates clean power into the evening in {rec.zone_name or req.city} "
                "when rooftop solar slows down."
            )
        elif rec.category == "battery":
            why = (
                "Stores cheap surplus power during quiet hours and releases it during the evening rush "
                "to prevent transformer overloads."
            )
        else:
            why = (
                f"Encourages flexible power use (like EV charging and cooling) in {rec.zone_name or 'high-load zones'} "
                "to run at night instead of peak evening hours — at zero construction cost."
            )
        actions.append(
            ExplainAction(
                rank=idx,
                action=rec.title.replace("BESS", "Grid Battery"),
                why=why,
                expected_impact=(
                    f"Save {_fmt_inr(rec.expected_cost_savings_usd)} • "
                    f"-{rec.expected_co2_reduction_tons:,.1f} t CO₂ • "
                    f"-{rec.expected_peak_reduction_mw} MW peak"
                ),
            )
        )

    if not actions:
        actions.append(
            ExplainAction(
                rank=1,
                action="Keep current grid battery schedule",
                why="Existing solar, wind, and battery capacity already meet demand safely without overloading feeders.",
                expected_impact=f"Peak {opt.summary.optimized_peak_mw} MW • Cost {_fmt_inr(opt.summary.optimized_cost_usd)}",
            )
        )

    planner_notes = (
        f"Investment needed: {_fmt_inr(opt.summary.budget_used_usd)} out of your "
        f"{_fmt_inr(opt.summary.budget_usd)} budget, with zero unserved electricity demand."
        if opt.summary.optimized_unmet_mwh <= 0.01
        else f"Investment needed: {_fmt_inr(opt.summary.budget_used_usd)} out of {_fmt_inr(opt.summary.budget_usd)} "
        f"({opt.summary.optimized_unmet_mwh} MWh still unmet)."
    )

    return ExplainResponse(
        provider="smart-brief",
        model="planner-summary",
        executive_summary=exec_summary,
        top_actions=actions,
        planner_notes=planner_notes,
    )


def _parse_llm_json(raw_text: str) -> dict[str, Any]:
    cleaned = raw_text.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.strip("`")
        if cleaned.startswith("json"):
            cleaned = cleaned[4:].strip()
    return json.loads(cleaned)


def generate_planner_explanation(req: ExplainRequest) -> ExplainResponse:
    """Call Gemini or OpenAI REST API if configured, otherwise return a deterministic planner brief."""
    gemini_key = settings.gemini_api_key or os.getenv("GEMINI_API_KEY")
    openai_key = settings.openai_api_key or os.getenv("OPENAI_API_KEY")
    prompt = _build_prompt(req)

    if gemini_key:
        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{settings.gemini_model}:generateContent?key={gemini_key}"
        )
        body = {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"responseMimeType": "application/json", "temperature": 0.2},
        }
        try:
            resp = httpx.post(url, json=body, timeout=settings.http_timeout_seconds)
            resp.raise_for_status()
            data = resp.json()
            text = data["candidates"][0]["content"]["parts"][0]["text"]
            parsed = _parse_llm_json(text)
            actions = [ExplainAction(**a) for a in parsed["top_actions"][:3]]
            return ExplainResponse(
                provider="gemini",
                model=settings.gemini_model,
                executive_summary=parsed["executive_summary"],
                top_actions=actions,
                planner_notes=parsed.get("planner_notes", ""),
            )
        except Exception:
            return _fallback_explanation(req, reason="gemini-fallback")

    if openai_key:
        url = "https://api.openai.com/v1/chat/completions"
        headers = {"Authorization": f"Bearer {openai_key}", "Content-Type": "application/json"}
        body = {
            "model": settings.openai_model,
            "response_format": {"type": "json_object"},
            "temperature": 0.2,
            "messages": [
                {"role": "system", "content": "You are a helpful urban energy planning advisor."},
                {"role": "user", "content": prompt},
            ],
        }
        try:
            resp = httpx.post(url, headers=headers, json=body, timeout=settings.http_timeout_seconds)
            resp.raise_for_status()
            data = resp.json()
            text = data["choices"][0]["message"]["content"]
            parsed = _parse_llm_json(text)
            actions = [ExplainAction(**a) for a in parsed["top_actions"][:3]]
            return ExplainResponse(
                provider="openai",
                model=settings.openai_model,
                executive_summary=parsed["executive_summary"],
                top_actions=actions,
                planner_notes=parsed.get("planner_notes", ""),
            )
        except Exception:
            return _fallback_explanation(req, reason="openai-fallback")

    return _fallback_explanation(req, reason="no-api-key")
