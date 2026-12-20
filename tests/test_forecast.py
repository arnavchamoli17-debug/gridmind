
"""Tests for the GRIDMIND scikit-learn demand forecasting module and /forecast/demand endpoint."""

from datetime import datetime, timedelta
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base, get_db
from app.main import app
from app.services.weather_service import _generate_fallback_weather


def test_demand_forecast_endpoint(tmp_path, monkeypatch):
    db_path = tmp_path / "test_forecast.db"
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

    # 21 days of historical weather + 7 days (168h) of forecast weather
    def fake_fetch(lat: float, lng: float, timezone_name: str = "Asia/Kolkata", **_kwargs):
        now = datetime(2025, 6, 15, 0, 0)
        hist = _generate_fallback_weather(now - timedelta(hours=503), now, is_forecast=False, seed=7)
        fcst = _generate_fallback_weather(now + timedelta(hours=1), now + timedelta(hours=168), is_forecast=True, seed=8)
        return hist + fcst, "test-synthetic"

    monkeypatch.setattr("app.services.data_generator.fetch_open_meteo_weather", fake_fetch)

    with TestClient(app) as client:
        seed_res = client.post("/api/v1/data/seed?city=Dehradun&force=true")
        assert seed_res.status_code == 200

        res = client.get("/api/v1/forecast/demand?city=Dehradun&horizon=both")
        assert res.status_code == 200
        body = res.json()

        assert body["city"] == "Dehradun"
        assert "HistGradientBoostingRegressor" in body["model_name"]
        assert body["overall_mae_mw"] >= 0
        assert body["overall_mape_pct"] >= 0
        assert len(body["zone_metrics"]) == 6
        # 24h * 6 zones = 144 points, 7d (168h) * 6 zones = 1008 points
        assert len(body["forecast_24h"]) == 144
        assert len(body["forecast_7d"]) == 1008
        assert len(body["validation_comparison"]) > 0

    app.dependency_overrides.clear()
