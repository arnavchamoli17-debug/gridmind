"""Tests for the GRIDMIND Digital Twin Scenario Simulator (/simulate)."""

from datetime import datetime, timedelta
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base, get_db
from app.main import app
from app.services.weather_service import _generate_fallback_weather


def test_simulate_scenarios_endpoint(tmp_path, monkeypatch):
    db_path = tmp_path / "test_simulate.db"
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
        hist = _generate_fallback_weather(now - timedelta(hours=503), now, is_forecast=False, seed=31)
        fcst = _generate_fallback_weather(now + timedelta(hours=1), now + timedelta(hours=48), is_forecast=True, seed=32)
        return hist + fcst, "test-synthetic"

    monkeypatch.setattr("app.services.data_generator.fetch_open_meteo_weather", fake_fetch)

    with TestClient(app) as client:
        assert client.post("/api/v1/data/seed?city=Dehradun&force=true").status_code == 200

        # 1. Heatwave + 30% demand growth + EV adoption should raise peak load, cost, and CO2
        res_stress = client.post(
            "/api/v1/simulate",
            json={
                "city": "Dehradun",
                "horizon": "24h",
                "heatwave": True,
                "demand_growth_pct": 30.0,
                "ev_adoption_pct": 25.0,
            },
        )
        assert res_stress.status_code == 200
        body = res_stress.json()
        assert body["delta"]["peak_load_mw"] > 0
        assert body["delta"]["estimated_cost_usd"] > 0
        assert body["delta"]["co2_emissions_tons"] > 0
        assert len(body["timeline"]) == 24

        # 2. New solar farm + added battery should reduce cost and CO2 vs baseline
        res_green = client.post(
            "/simulate",
            json={
                "city": "Dehradun",
                "horizon": "24h",
                "new_solar_farm_mw": 60.0,
                "added_battery_mwh": 80.0,
            },
        )
        assert res_green.status_code == 200
        green = res_green.json()
        assert green["delta"]["estimated_cost_usd"] < 0
        assert green["delta"]["co2_emissions_tons"] < 0

    app.dependency_overrides.clear()
