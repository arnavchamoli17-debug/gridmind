"""FastAPI router for plain-English LLM explanation of simulation & optimization results."""

from fastapi import APIRouter

from app.schemas.explain import ExplainRequest, ExplainResponse
from app.services.explain_service import generate_planner_explanation

router = APIRouter(tags=["Explainability"])


@router.post("/explain", response_model=ExplainResponse)
def explain_plan(payload: ExplainRequest) -> ExplainResponse:
    """Turn simulation & optimization results into a plain-English planner summary with top 3 actions."""
    return generate_planner_explanation(payload)
