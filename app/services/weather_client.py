# Fetches live geocoding and weather forecast data exclusively from the Open-Meteo API.

from typing import Any
import httpx

from app.config import settings
from app.schemas import DailyForecast, WeatherData

WMO_CODE_MAP: dict[int, str] = {
    0: "Clear sky",
    1: "Mainly clear",
    2: "Partly cloudy",
    3: "Overcast",
    45: "Fog",
    48: "Depositing rime fog",
    51: "Light drizzle",
    53: "Moderate drizzle",
    55: "Dense drizzle",
    61: "Slight rain",
    63: "Moderate rain",
    65: "Heavy rain",
    71: "Slight snow",
    73: "Moderate snow",
    75: "Heavy snow",
    80: "Slight rain showers",
    81: "Moderate rain showers",
    82: "Violent rain showers",
    95: "Thunderstorm",
    96: "Thunderstorm with hail",
    99: "Severe thunderstorm with hail",
}


class CityNotFoundError(Exception):
    """Raised when Open-Meteo geocoding finds no matching city."""


class WeatherAPIError(Exception):
    """Raised when the Open-Meteo API fails or returns invalid data."""


def describe_weather_code(code: int) -> str:
    """Convert a numeric WMO weather code into a human-readable condition."""
    return WMO_CODE_MAP.get(code, "Variable conditions")


class OpenMeteoClient:
    """Client responsible for all HTTP calls to Open-Meteo endpoints."""

    def __init__(
        self,
        geocoding_url: str | None = None,
        forecast_url: str | None = None,
        timeout: float | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.geocoding_url = geocoding_url or settings.geocoding_url
        self.forecast_url = forecast_url or settings.forecast_url
        self.timeout = timeout if timeout is not None else settings.weather_timeout_seconds
        self.transport = transport

    def _build_async_client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(timeout=self.timeout, transport=self.transport)

    async def geocode_city(self, city_name: str) -> dict[str, Any]:
        """Resolve a city name into coordinates and country using Open-Meteo Geocoding."""
        params = {"name": city_name.strip(), "count": 1, "language": "en", "format": "json"}
        try:
            async with self._build_async_client() as client:
                response = await client.get(self.geocoding_url, params=params)
                response.raise_for_status()
                payload = response.json()
        except httpx.HTTPError as exc:
            raise WeatherAPIError(f"Geocoding request failed: {exc}") from exc

        results = payload.get("results")
        if not results:
            raise CityNotFoundError(f"City '{city_name}' was not found.")
        return results[0]

    async def fetch_forecast(self, latitude: float, longitude: float) -> dict[str, Any]:
        """Fetch current weather and 5-day daily forecast from Open-Meteo."""
        params = {
            "latitude": latitude,
            "longitude": longitude,
            "current": (
                "temperature_2m,relative_humidity_2m,apparent_temperature,"
                "is_day,weather_code,wind_speed_10m"
            ),
            "daily": "weather_code,temperature_2m_max,temperature_2m_min",
            "timezone": "auto",
            "forecast_days": 5,
        }
        try:
            async with self._build_async_client() as client:
                response = await client.get(self.forecast_url, params=params)
                response.raise_for_status()
                return response.json()
        except httpx.HTTPError as exc:
            raise WeatherAPIError(f"Forecast request failed: {exc}") from exc

    async def get_weather_for_city(self, city_name: str) -> WeatherData:
        """Fetch and combine geocoding and forecast data into a WeatherData model."""
        location = await self.geocode_city(city_name)
        latitude = float(location["latitude"])
        longitude = float(location["longitude"])
        forecast_payload = await self.fetch_forecast(latitude, longitude)

        current = forecast_payload.get("current")
        if not current:
            raise WeatherAPIError("Missing 'current' weather section in Open-Meteo response.")

        weather_code = int(current.get("weather_code", 0))
        daily_raw = forecast_payload.get("daily", {})
        dates = daily_raw.get("time", [])
        codes = daily_raw.get("weather_code", [])
        max_temps = daily_raw.get("temperature_2m_max", [])
        min_temps = daily_raw.get("temperature_2m_min", [])

        daily_items: list[DailyForecast] = []
        for idx, date_str in enumerate(dates):
            day_code = int(codes[idx]) if idx < len(codes) else 0
            daily_items.append(
                DailyForecast(
                    date=date_str,
                    temp_max_c=float(max_temps[idx]) if idx < len(max_temps) else 0.0,
                    temp_min_c=float(min_temps[idx]) if idx < len(min_temps) else 0.0,
                    weather_code=day_code,
                    condition=describe_weather_code(day_code),
                )
            )

        return WeatherData(
            city=str(location.get("name", city_name.strip())),
            country=str(location.get("country", "")),
            latitude=latitude,
            longitude=longitude,
            temperature_c=float(current["temperature_2m"]),
            feels_like_c=float(current.get("apparent_temperature", current["temperature_2m"])),
            humidity_percent=int(current.get("relative_humidity_2m", 0)),
            wind_speed_kmh=float(current.get("wind_speed_10m", 0.0)),
            weather_code=weather_code,
            condition=describe_weather_code(weather_code),
            is_day=bool(current.get("is_day", 1)),
            cached=False,
            forecast=daily_items,
        )


weather_client = OpenMeteoClient()
