# Tests OpenMeteoClient geocoding, forecast parsing, and error handling using MockTransport.

import asyncio
import httpx
import pytest

from app.services.weather_client import (
    CityNotFoundError,
    OpenMeteoClient,
    WeatherAPIError,
    describe_weather_code,
)


def test_describe_weather_code() -> None:
    assert describe_weather_code(0) == "Clear sky"
    assert describe_weather_code(95) == "Thunderstorm"
    assert describe_weather_code(999) == "Variable conditions"


def test_get_weather_for_city_success() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if "geocoding-api.open-meteo.com" in str(request.url):
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "name": "Mumbai",
                            "country": "India",
                            "latitude": 19.076,
                            "longitude": 72.8777,
                        }
                    ]
                },
            )
        return httpx.Response(
            200,
            json={
                "current": {
                    "temperature_2m": 31.5,
                    "apparent_temperature": 34.0,
                    "relative_humidity_2m": 70,
                    "wind_speed_10m": 14.2,
                    "weather_code": 2,
                    "is_day": 1,
                },
                "daily": {
                    "time": ["2026-12-04", "2026-12-05"],
                    "weather_code": [2, 61],
                    "temperature_2m_max": [32.0, 30.0],
                    "temperature_2m_min": [25.0, 24.0],
                },
            },
        )

    client = OpenMeteoClient(transport=httpx.MockTransport(handler))
    result = asyncio.run(client.get_weather_for_city("Mumbai"))

    assert result.city == "Mumbai"
    assert result.country == "India"
    assert result.temperature_c == 31.5
    assert result.humidity_percent == 70
    assert result.condition == "Partly cloudy"
    assert len(result.forecast) == 2
    assert result.forecast[1].condition == "Slight rain"


def test_city_not_found_raises() -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={})

    client = OpenMeteoClient(transport=httpx.MockTransport(handler))
    with pytest.raises(CityNotFoundError):
        asyncio.run(client.get_weather_for_city("AtlantisNowhere"))


def test_http_error_raises_weather_api_error() -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(500, json={"error": True})

    client = OpenMeteoClient(transport=httpx.MockTransport(handler))
    with pytest.raises(WeatherAPIError):
        asyncio.run(client.get_weather_for_city("Mumbai"))
