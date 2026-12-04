# Defines Pydantic schemas for validating SkyCast API requests and responses.

from datetime import datetime
from pydantic import BaseModel, ConfigDict, Field, field_validator


class HealthResponse(BaseModel):
    """Schema for the health check endpoint."""

    status: str


class DailyForecast(BaseModel):
    """Schema for a single day's forecast summary."""

    date: str
    temp_max_c: float
    temp_min_c: float
    weather_code: int
    condition: str


class WeatherData(BaseModel):
    """Schema for current weather and 5-day forecast of a city."""

    city: str
    country: str
    latitude: float
    longitude: float
    temperature_c: float
    feels_like_c: float
    humidity_percent: int
    wind_speed_kmh: float
    weather_code: int
    condition: str
    is_day: bool
    cached: bool = False
    forecast: list[DailyForecast] = Field(default_factory=list)


class CityCreate(BaseModel):
    """Schema for adding a new city to the saved list."""

    name: str = Field(..., min_length=1, max_length=100)
    country: str = Field(default="", max_length=100)
    region: str = Field(default="World", max_length=20)
    latitude: float | None = None
    longitude: float | None = None

    @field_validator("name")
    @classmethod
    def clean_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("City name cannot be empty.")
        return cleaned


class CityOut(BaseModel):
    """Schema for returning a saved city from SQLite."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    country: str
    region: str
    latitude: float | None
    longitude: float | None
    created_at: datetime


class HistoryOut(BaseModel):
    """Schema for returning recent weather search history."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    city_name: str
    temperature_c: float
    condition: str
    searched_at: datetime
