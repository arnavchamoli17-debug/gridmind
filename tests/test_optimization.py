"""Tests for the GRIDMIND Multi-Objective Optimization Engine (/optimize)."""

from datetime import datetime, timedelta
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base, get_db
from app.main import app
from app.services.weather_service import _generate_fallback_weather


def test_optimize_endpoint_and_constraints(tmp_path, monkeypatch):
    db_path = tmp_path / "test_optimize.db"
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
        hist = _generate_fallback_weather(now - timedelta(hours=503), now, is_forecast=False, seed=41)
        fcst = _generate_fallback_weather(now + timedelta(hours=1), now + timedelta(hours=48), is_forecast=True, seed=42)
        return hist + fcst, "test-synthetic"

    monkeypatch.setattr("app.services.data_generator.fetch_open_meteo_weather", fake_fetch)

    with TestClient(app) as client:
        assert client.post("/api/v1/data/seed?city=Dehradun&force=true").status_code == 200

        budget = 1_000_000_000.0
        res = client.post(
            "/api/v1/optimize",
            json={
                "city": "Dehradun",
                "horizon": "24h",
                "budget_usd": budget,
                "weight_cost": 0.4,
                "weight_peak": 0.3,
                "weight_carbon": 0.2,
                "weight_unmet": 0.1,
                "max_add_solar_per_zone_mw": 15.0,
                "max_add_wind_per_zone_mw": 10.0,
                "max_add_battery_mwh": 80.0,
                "flexible_load_pct": 15.0,
            },
        )
        assert res.status_code == 200
        body = res.json()
        assert body["solver_status"] == "optimal"
        assert body["summary"]["budget_used_usd"] <= budget + 1.0
        assert body["summary"]["cost_savings_usd"] >= 0.0
        assert body["summary"]["peak_reduction_mw"] >= 0.0
        assert body["summary"]["co2_reduction_tons"] >= 0.0
        assert len(body["timeline"]) == 24
        assert len(body["recommendations"]) >= 1
        assert [r["rank"] for r in body["recommendations"]] == list(range(1, len(body["recommendations"]) + 1))

        for zd in body["zone_decisions"]:
            assert 0.0 <= zd["add_solar_mw"] <= 15.01
            assert 0.0 <= zd["add_wind_mw"] <= 10.01

        assert 0.0 <= body["battery_decision"]["added_capacity_mwh"] <= 80.01

        # Zero budget should still optimize via BESS dispatch & load shifting with zero capex
        res_zero = client.post(
            "/optimize",
            json={
                "city": "Dehradun",
                "horizon": "24h",
                "budget_usd": 0.0,
                "weight_cost": 0.25,
                "weight_peak": 0.5,
                "weight_carbon": 0.15,
                "weight_unmet": 0.1,
            },
        )
        assert res_zero.status_code == 200
        zero_body = res_zero.json()
        assert zero_body["summary"]["budget_used_usd"] == 0.0
        assert zero_body["summary"]["peak_reduction_mw"] >= 0.0

    app.dependency_overrides.clear()
