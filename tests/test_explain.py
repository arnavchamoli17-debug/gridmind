"""Tests for the GRIDMIND /explain LLM explanation endpoint."""

from datetime import datetime, timedelta
import json
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base, get_db
from app.main import app
from app.services.weather_service import _generate_fallback_weather


def test_explain_endpoint_fallback_and_llm(tmp_path, monkeypatch):
    db_path = tmp_path / "test_explain.db"
    engine = create_engine(f"sqlite:///{db_path.as_posix()}", connect_args={"check_same_thread": False})
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db

    def fake_fetch(lat: float, lng: float, timezone_name: str = "Asia/Kolkata", **_kwargs):
        now = datetime(2025, 6, 15, 0, 0)
        hist = _generate_fallback_weather(now - timedelta(hours=503), now, is_forecast=False, seed=51)
        fcst = _generate_fallback_weather(now + timedelta(hours=1), now + timedelta(hours=48), is_forecast=True, seed=52)
        return hist + fcst, "test-synthetic"

    monkeypatch.setattr("app.services.data_generator.fetch_open_meteo_weather", fake_fetch)

    with TestClient(app) as client:
        assert client.post("/api/v1/data/seed?city=Dehradun&force=true").status_code == 200
        sim = client.post("/api/v1/simulate", json={"city": "Dehradun", "horizon": "24h", "heatwave": True}).json()
        opt = client.post("/api/v1/optimize", json={"city": "Dehradun", "horizon": "24h"}).json()

        # 1. Fallback without API keys
        monkeypatch.delenv("GEMINI_API_KEY", raising=False)
        monkeypatch.delenv("OPENAI_API_KEY", raising=False)
        res = client.post(
            "/api/v1/explain",
            json={"city": "Dehradun", "horizon": "24h", "simulation": sim, "optimization": opt},
        )
        assert res.status_code == 200
        body = res.json()
        assert body["executive_summary"]
        assert 1 <= len(body["top_actions"]) <= 3
        assert body["top_actions"][0]["why"]

        # 2. Mocked Gemini API response
        monkeypatch.setenv("GEMINI_API_KEY", "test-key")

        class FakeResp:
            def raise_for_status(self):
                return None

            def json(self):
                return {
                    "candidates": [
                        {
                            "content": {
                                "parts": [
                                    {
                                        "text": json.dumps(
                                            {
                                                "executive_summary": "Heatwave raises peak load; solar and storage offset it.",
                                                "top_actions": [
                                                    {
                                                        "rank": 1,
                                                        "action": "Add Solar PV",
                                                        "why": "Cuts daytime imports.",
                                                        "expected_impact": "Save $10,000",
                                                    },
                                                    {
                                                        "rank": 2,
                                                        "action": "Expand BESS",
                                                        "why": "Shaves evening peak.",
                                                        "expected_impact": "-15 MW peak",
                                                    },
                                                    {
                                                        "rank": 3,
                                                        "action": "Shift Flexible Loads",
                                                        "why": "Moves EV/HVAC off-peak.",
                                                        "expected_impact": "Zero capex savings",
                                                    },
                                                ],
                                                "planner_notes": "Within budget.",
                                            }
                                        )
                                    }
                                ]
                            }
                        }
                    ]
                }

        monkeypatch.setattr("app.services.explain_service.httpx.post", lambda *a, **kw: FakeResp())
        res_llm = client.post(
            "/explain",
            json={"city": "Dehradun", "horizon": "24h", "simulation": sim, "optimization": opt},
        )
        assert res_llm.status_code == 200
        llm_body = res_llm.json()
        assert llm_body["provider"] == "gemini"
        assert len(llm_body["top_actions"]) == 3

    app.dependency_overrides.clear()
