"""Tests for the GRIDMIND data layer (zones, Open-Meteo fallback/parsing, synthetic load, REST API)."""

from datetime import datetime, timedelta
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base, get_db
from app.main import app
from app.services.weather_service import _generate_fallback_weather, _parse_open_meteo_hourly


def test_parse_open_meteo_hourly():
    payload = {
        "hourly": {
            "time": ["2025-05-01T00:00", "2025-05-01T12:00"],
            "temperature_2m": [21.5, 33.2],
            "shortwave_radiation": [0.0, 780.4],
            "wind_speed_10m": [1.4, 3.1],
        }
    }
    pts = _parse_open_meteo_hourly(payload, is_forecast=False)
    assert len(pts) == 2
    assert pts[0].temperature_c == 21.5
    assert pts[1].solar_radiation_wm2 == 780.4
    assert pts[1].wind_speed_ms == 3.1


def test_data_layer_seed_and_endpoints(tmp_path, monkeypatch):
    db_path = tmp_path / "test_gridmind.db"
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

    # Stub Open-Meteo fetch with 72 hours of deterministic fallback weather for fast test execution
    def fake_fetch(lat: float, lng: float, timezone_name: str = "Asia/Kolkata", **_kwargs):
        now = datetime(2025, 6, 1, 0, 0)
        hist = _generate_fallback_weather(now - timedelta(hours=71), now, is_forecast=False, seed=1)
        fcst = _generate_fallback_weather(now + timedelta(hours=1), now + timedelta(hours=24), is_forecast=True, seed=2)
        return hist + fcst, "test-synthetic"

    monkeypatch.setattr("app.services.data_generator.fetch_open_meteo_weather", fake_fetch)

    with TestClient(app) as client:
        # 1. Seed Dehradun
        r = client.post("/api/v1/data/seed?city=Dehradun&force=true")
        assert r.status_code == 200
        data = r.json()
        assert data["city"] == "Dehradun"
        assert data["zones_created"] == 6
        assert data["weather_records"] == 96
        assert data["consumption_records"] == 72 * 6

        # 2. Cities endpoint
        r = client.get("/api/v1/data/cities")
        assert r.status_code == 200
        assert r.json()[0]["zone_count"] == 6

        # 3. Zones endpoint
        r = client.get("/api/v1/data/zones?city=Dehradun")
        assert r.status_code == 200
        zones = r.json()
        assert len(zones) == 6
        assert all("lat" in z and "lng" in z and len(z["polygon"]) == 6 for z in zones)

        # 4. Weather endpoint
        r = client.get("/api/v1/data/weather?city=Dehradun&limit=200")
        assert r.status_code == 200
        assert r.json()["count"] == 96

        # 5. Consumption endpoint (hourly + daily)
        r = client.get(f"/api/v1/data/consumption?city=Dehradun&zone_id={zones[0]['id']}&resolution=hourly")
        assert r.status_code == 200
        assert r.json()["count"] == 72

        r = client.get("/api/v1/data/consumption?city=Dehradun&resolution=daily")
        assert r.status_code == 200
        assert r.json()["count"] > 0

        # 6. Summary endpoint
        r = client.get("/api/v1/data/consumption/summary?city=Dehradun")
        assert r.status_code == 200
        summary = r.json()
        assert len(summary["zones"]) == 6
        assert summary["total_avg_load_mw"] > 0

    app.dependency_overrides.clear()
