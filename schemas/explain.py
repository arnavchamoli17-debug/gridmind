"""Pydantic schemas for the GRIDMIND Plain-English LLM Explanation endpoint."""

from typing import Literal
from pydantic import BaseModel

from app.schemas.optimization import OptimizationResponse
from app.schemas.simulation import SimulationResponse


class ExplainRequest(BaseModel):
    city: str = "Dehradun"
    horizon: Literal["24h", "7d"] = "24h"
    simulation: SimulationResponse
    optimization: OptimizationResponse


class ExplainAction(BaseModel):
    rank: int
    action: str
    why: str
    expected_impact: str


class ExplainResponse(BaseModel):
    provider: str
    model: str
    executive_summary: str
    top_actions: list[ExplainAction]
    planner_notes: str
