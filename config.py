"""Application configuration for GRIDMIND."""

from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


BASE_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    """Runtime settings loaded from environment or defaults."""

    app_name: str = "GRIDMIND"
    app_version: str = "0.1.0"
    api_prefix: str = "/api/v1"
    database_url: str = f"sqlite:///{(BASE_DIR / 'gridmind.db').as_posix()}"

    default_city: str = "Dehradun"
    default_lat: float = 30.3165
    default_lng: float = 78.0322
    default_timezone: str = "Asia/Kolkata"

    open_meteo_archive_url: str = "https://archive-api.open-meteo.com/v1/archive"
    open_meteo_forecast_url: str = "https://api.open-meteo.com/v1/forecast"
    weather_history_days: int = 730
    weather_forecast_days: int = 7
    http_timeout_seconds: float = 20.0

    cors_origins: list[str] = ["http://localhost:5173", "http://127.0.0.1:5173"]

    openai_api_key: str | None = None
    gemini_api_key: str | None = None
    openai_model: str = "gpt-4o-mini"
    gemini_model: str = "gemini-2.5-flash"

    model_config = SettingsConfigDict(env_prefix="GRIDMIND_", extra="ignore")


settings = Settings()
