# Loads SkyCast application settings from environment variables with safe defaults.

from dataclasses import dataclass
import os
from dotenv import load_dotenv

load_dotenv()


@dataclass(frozen=True)
class Settings:
    """Application configuration loaded from environment variables."""

    app_name: str = os.getenv("APP_NAME", "SkyCast")
    app_env: str = os.getenv("APP_ENV", "development")
    debug: bool = os.getenv("DEBUG", "true").lower() == "true"
    database_url: str = os.getenv("DATABASE_URL", "sqlite:///./skycast.db")
    geocoding_url: str = os.getenv(
        "OPEN_METEO_GEOCODING_URL",
        "https://geocoding-api.open-meteo.com/v1/search",
    )
    forecast_url: str = os.getenv(
        "OPEN_METEO_FORECAST_URL",
        "https://api.open-meteo.com/v1/forecast",
    )
    weather_timeout_seconds: float = float(os.getenv("WEATHER_TIMEOUT_SECONDS", "10.0"))
    cache_ttl_seconds: int = int(os.getenv("CACHE_TTL_SECONDS", "600"))


settings = Settings()
