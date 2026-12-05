# Fetches live geocoding and weather forecast data exclusively from the Open-Meteo API.

from typing import Any
import httpx

from app.config import settings
from app.schemas import DailyForecast, WeatherData

OPEN_METEO_GEOCODING_URL = "https://geocoding-api.open-meteo.com/v1/search"
OPEN_METEO_FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
DEFAULT_TIMEOUT_SECONDS = 10.0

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


class WeatherTimeoutError(WeatherAPIError):
    """Raised when a request to Open-Meteo exceeds the timeout."""


class InvalidWeatherResponseError(WeatherAPIError):
    """Raised when Open-Meteo returns malformed or incomplete JSON."""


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
        self.geocoding_url = geocoding_url or settings.geocoding_url or OPEN_METEO_GEOCODING_URL
        self.forecast_url = forecast_url or settings.forecast_url or OPEN_METEO_FORECAST_URL
        timeout_seconds = timeout if timeout is not None else DEFAULT_TIMEOUT_SECONDS
        self.timeout = httpx.Timeout(timeout_seconds)
        self.transport = transport

    def _build_async_client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(timeout=self.timeout, transport=self.transport)

    async def _get_json(self, url: str, params: dict[str, Any], label: str) -> dict[str, Any]:
        """Perform a GET request and return parsed JSON with consistent error handling."""
        try:
            async with self._build_async_client() as client:
                response = await client.get(url, params=params)
                response.raise_for_status()
                payload = response.json()
        except httpx.TimeoutException as exc:
            raise WeatherTimeoutError(f"{label} request timed out after {self.timeout.read}s.") from exc
        except httpx.HTTPStatusError as exc:
            raise WeatherAPIError(
                f"{label} request failed with HTTP {exc.response.status_code}."
            ) from exc
        except httpx.HTTPError as exc:
            raise WeatherAPIError(f"{label} request failed: {exc}") from exc
        except ValueError as exc:
            raise InvalidWeatherResponseError(f"{label} returned invalid JSON.") from exc

        if not isinstance(payload, dict):
            raise InvalidWeatherResponseError(f"{label} response must be a JSON object.")
        return payload

    async def search_cities(self, name: str, count: int = 5) -> list[dict[str, Any]]:
        """Search matching cities using the Open-Meteo Geocoding API."""
        cleaned = name.strip()
        if not cleaned:
            return []

        params = {"name": cleaned, "count": count, "language": "en", "format": "json"}
        payload = await self._get_json(self.geocoding_url, params=params, label="Geocoding")

        raw_results = payload.get("results")
        if raw_results is None:
            return []
        if not isinstance(raw_results, list):
            raise InvalidWeatherResponseError("Geocoding 'results' field must be a list.")

        cities: list[dict[str, Any]] = []
        for item in raw_results:
            if not isinstance(item, dict):
                continue
            try:
                cities.append(
                    {
                        "name": str(item["name"]),
                        "country": str(item.get("country", "")),
                        "latitude": float(item["latitude"]),
                        "longitude": float(item["longitude"]),
                    }
                )
            except (KeyError, TypeError, ValueError) as exc:
                raise InvalidWeatherResponseError(
                    "Geocoding result is missing required city fields."
                ) from exc
        return cities

    async def geocode_city(self, city_name: str) -> dict[str, Any]:
        """Resolve a single city name into coordinates and country."""
        matches = await self.search_cities(city_name, count=1)
        if not matches:
            raise CityNotFoundError(f"City '{city_name}' was not found.")
        return matches[0]

    async def fetch_forecast(
        self,
        latitude: float,
        longitude: float,
        forecast_days: int = 7,
    ) -> dict[str, Any]:
        """Fetch raw current weather and daily forecast JSON from Open-Meteo."""
        params = {
            "latitude": latitude,
            "longitude": longitude,
            "current": (
                "temperature_2m,relative_humidity_2m,apparent_temperature,"
                "is_day,weather_code,wind_speed_10m"
            ),
            "daily": "weather_code,temperature_2m_max,temperature_2m_min",
            "timezone": "auto",
            "forecast_days": forecast_days,
        }
        return await self._get_json(self.forecast_url, params=params, label="Forecast")

    @staticmethod
    def _parse_daily_forecast(payload: dict[str, Any]) -> list[dict[str, Any]]:
        """Extract normalized daily forecast entries from an Open-Meteo response."""
        daily_raw = payload.get("daily", {})
        if daily_raw is None:
            return []
        if not isinstance(daily_raw, dict):
            raise InvalidWeatherResponseError("Forecast 'daily' section must be an object.")

        dates = daily_raw.get("time", [])
        codes = daily_raw.get("weather_code", [])
        max_temps = daily_raw.get("temperature_2m_max", [])
        min_temps = daily_raw.get("temperature_2m_min", [])

        if not isinstance(dates, list):
            raise InvalidWeatherResponseError("Forecast 'daily.time' must be a list.")

        items: list[dict[str, Any]] = []
        for idx, date_str in enumerate(dates):
            try:
                day_code = int(codes[idx]) if idx < len(codes) else 0
                temp_max = float(max_temps[idx]) if idx < len(max_temps) else 0.0
                temp_min = float(min_temps[idx]) if idx < len(min_temps) else 0.0
            except (TypeError, ValueError) as exc:
                raise InvalidWeatherResponseError("Daily forecast contains invalid numeric data.") from exc

            items.append(
                {
                    "date": str(date_str),
                    "temp_max_c": temp_max,
                    "temp_min_c": temp_min,
                    "weather_code": day_code,
                    "condition": describe_weather_code(day_code),
                }
            )
        return items

    async def get_weather_by_coords(
        self,
        latitude: float,
        longitude: float,
        forecast_days: int = 7,
    ) -> dict[str, Any]:
        """Fetch and normalize current weather and 7-day forecast for coordinates."""
        payload = await self.fetch_forecast(latitude, longitude, forecast_days=forecast_days)
        current = payload.get("current")
        if not isinstance(current, dict):
            raise InvalidWeatherResponseError("Missing 'current' weather section in Open-Meteo response.")

        try:
            temperature_c = float(current["temperature_2m"])
            wind_speed_kmh = float(current["wind_speed_10m"])
            weather_code = int(current.get("weather_code", 0))
            feels_like_c = (
                float(current["apparent_temperature"])
                if current.get("apparent_temperature") is not None
                else temperature_c
            )
            humidity_percent = (
                int(current["relative_humidity_2m"])
                if current.get("relative_humidity_2m") is not None
                else None
            )
        except (KeyError, TypeError, ValueError) as exc:
            raise InvalidWeatherResponseError("Missing or invalid fields in 'current' weather.") from exc

        daily_items = self._parse_daily_forecast(payload)
        return {
            "latitude": float(payload.get("latitude", latitude)),
            "longitude": float(payload.get("longitude", longitude)),
            "timezone": str(payload.get("timezone", "auto")),
            "current": {
                "temperature_c": temperature_c,
                "feels_like_c": feels_like_c,
                "humidity_percent": humidity_percent,
                "wind_speed_kmh": wind_speed_kmh,
                "weather_code": weather_code,
                "condition": describe_weather_code(weather_code),
                "is_day": bool(current.get("is_day", 1)),
            },
            "daily_forecast": daily_items,
        }

    async def get_weather_for_city(self, city_name: str) -> WeatherData:
        """Fetch and combine geocoding and forecast data into a WeatherData model."""
        location = await self.geocode_city(city_name)
        latitude = float(location["latitude"])
        longitude = float(location["longitude"])
        forecast_data = await self.get_weather_by_coords(latitude, longitude, forecast_days=5)
        current = forecast_data["current"]
        daily_items = [DailyForecast(**item) for item in forecast_data["daily_forecast"]]

        return WeatherData(
            city=str(location.get("name", city_name.strip())),
            country=str(location.get("country", "")),
            latitude=latitude,
            longitude=longitude,
            temperature_c=current["temperature_c"],
            feels_like_c=current["feels_like_c"] if current["feels_like_c"] is not None else current["temperature_c"],
            humidity_percent=current["humidity_percent"] if current["humidity_percent"] is not None else 0,
            wind_speed_kmh=current["wind_speed_kmh"],
            weather_code=current["weather_code"],
            condition=current["condition"],
            is_day=current["is_day"],
            cached=False,
            forecast=daily_items,
        )


weather_client = OpenMeteoClient()
