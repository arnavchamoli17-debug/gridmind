"""Tests for the GRIDMIND Renewable Generation module and /forecast/renewables endpoint."""

from datetime import datetime, timedelta
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base, get_db
from app.main import app
from app.services.renewable_generation import compute_solar_output_mw, compute_wind_output_mw
from app.services.weather_service import _generate_fallback_weather


def test_solar_and_wind_physics():
    # Solar: higher ambient temp should derate output compared to 20 C
    mw_cool, area, derate_cool = compute_solar_output_mw(10.0, 900.0, 20.0)
    mw_hot, _, derate_hot = compute_solar_output_mw(10.0, 900.0, 42.0)
    assert area == 50_000.0
    assert derate_hot < derate_cool
    assert mw_hot < mw_cool

    # Wind power curve: cut-in (3 m/s), rated (12 m/s), cut-out (25 m/s)
    assert compute_wind_output_mw(10.0, 2.0) == 0.0
    mid = compute_wind_output_mw(10.0, 7.5)
    assert 0.0 < mid < 10.0
    assert compute_wind_output_mw(10.0, 14.0) == 10.0
    assert compute_wind_output_mw(10.0, 26.0) == 0.0


def test_renewables_endpoint_and_capacity_update(tmp_path, monkeypatch):
    db_path = tmp_path / "test_renewables.db"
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
        hist = _generate_fallback_weather(now - timedelta(hours=503), now, is_forecast=False, seed=11)
        fcst = _generate_fallback_weather(now + timedelta(hours=1), now + timedelta(hours=48), is_forecast=True, seed=12)
        return hist + fcst, "test-synthetic"

    monkeypatch.setattr("app.services.data_generator.fetch_open_meteo_weather", fake_fetch)

    with TestClient(app) as client:
        assert client.post("/api/v1/data/seed?city=Dehradun&force=true").status_code == 200
        zones = client.get("/api/v1/data/zones?city=Dehradun").json()
        target_zone_id = zones[0]["id"]

        # Update solar/wind capacities for zone 0
        patch_res = client.patch(
            f"/api/v1/data/zones/{target_zone_id}/capacities",
            json={"solar_capacity_mw": 25.0, "wind_capacity_mw": 8.0},
        )
        assert patch_res.status_code == 200
        assert patch_res.json()["solar_capacity_mw"] == 25.0
        assert patch_res.json()["wind_capacity_mw"] == 8.0

        # GET /forecast/renewables
        res = client.get("/api/v1/forecast/renewables?city=Dehradun&horizon=24h")
        assert res.status_code == 200
        body = res.json()
        assert body["city"] == "Dehradun"
        assert len(body["zone_summaries"]) == 6
        assert len(body["points"]) == 24 * 6
        assert body["total_solar_capacity_mw"] > 25.0

    app.dependency_overrides.clear()
