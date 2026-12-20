"""Tests for Grid Stress Analysis and Battery Storage Simulation modules."""

from datetime import datetime, timedelta
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base, get_db
from app.main import app
from app.services.grid_stress_analysis import compute_stress_score
from app.services.weather_service import _generate_fallback_weather


def test_stress_score_tiers():
    s_surplus, st_surplus = compute_stress_score(-10.0, 40.0)
    assert st_surplus == "surplus" and 0 <= s_surplus <= 40

    s_norm, st_norm = compute_stress_score(20.0, 40.0)
    assert st_norm == "normal" and s_norm < 42

    s_elev, st_elev = compute_stress_score(34.0, 40.0)
    assert st_elev == "elevated" and 42 <= s_elev <= 84

    s_over, st_over = compute_stress_score(48.0, 40.0)
    assert st_over == "peak_overload" and 84 < s_over <= 100


def test_grid_stress_and_battery_endpoints(tmp_path, monkeypatch):
    db_path = tmp_path / "test_stress_battery.db"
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
        hist = _generate_fallback_weather(now - timedelta(hours=503), now, is_forecast=False, seed=21)
        fcst = _generate_fallback_weather(now + timedelta(hours=1), now + timedelta(hours=48), is_forecast=True, seed=22)
        return hist + fcst, "test-synthetic"

    monkeypatch.setattr("app.services.data_generator.fetch_open_meteo_weather", fake_fetch)

    with TestClient(app) as client:
        assert client.post("/api/v1/data/seed?city=Dehradun&force=true").status_code == 200

        stress_res = client.get("/api/v1/grid/stress?city=Dehradun&horizon=24h")
        assert stress_res.status_code == 200
        stress = stress_res.json()
        assert len(stress["zone_summaries"]) == 6
        assert len(stress["points"]) == 144
        assert 0.0 <= stress["city_avg_stress_score"] <= 100.0
        assert all(len(z["polygon"]) == 6 for z in stress["zone_summaries"])

        bat_res = client.post(
            "/api/v1/battery/simulate",
            json={
                "city": "Dehradun",
                "horizon": "24h",
                "capacity_mwh": 80.0,
                "charge_rate_mw": 20.0,
                "discharge_rate_mw": 20.0,
                "efficiency": 0.90,
                "initial_soc_pct": 50.0,
            },
        )
        assert bat_res.status_code == 200
        bat = bat_res.json()
        assert len(bat["points"]) == 24
        assert bat["peak_after_mw"] <= bat["peak_before_mw"]
        assert bat["total_discharged_mwh"] > 0.0

    app.dependency_overrides.clear()
