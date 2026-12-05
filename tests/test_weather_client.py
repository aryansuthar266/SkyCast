# Tests OpenMeteoClient city search, 7-day forecast parsing, timeout, and error handling.

import asyncio
import httpx
import pytest

from app.services.weather_client import (
    CityNotFoundError,
    InvalidWeatherResponseError,
    OpenMeteoClient,
    WeatherAPIError,
    WeatherTimeoutError,
    describe_weather_code,
)


def test_describe_weather_code() -> None:
    assert describe_weather_code(0) == "Clear sky"
    assert describe_weather_code(95) == "Thunderstorm"
    assert describe_weather_code(999) == "Variable conditions"


def test_default_timeout_is_10_seconds() -> None:
    client = OpenMeteoClient()
    assert client.timeout.read == 10.0
    assert client.timeout.connect == 10.0


def test_search_cities_success() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert "geocoding-api.open-meteo.com" in str(request.url)
        return httpx.Response(
            200,
            json={
                "results": [
                    {
                        "name": "Pune",
                        "country": "India",
                        "latitude": 18.51957,
                        "longitude": 73.85535,
                    },
                    {
                        "name": "Pune District",
                        "country": "India",
                        "latitude": 18.5,
                        "longitude": 73.85,
                    },
                ]
            },
        )

    client = OpenMeteoClient(transport=httpx.MockTransport(handler))
    results = asyncio.run(client.search_cities("Pune"))

    assert len(results) == 2
    assert results[0] == {
        "name": "Pune",
        "country": "India",
        "latitude": 18.51957,
        "longitude": 73.85535,
    }


def test_search_cities_empty_results() -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"generationtime_ms": 0.5})

    client = OpenMeteoClient(transport=httpx.MockTransport(handler))
    assert asyncio.run(client.search_cities("NoSuchCity")) == []


def test_get_weather_by_coords_7_day_forecast() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert "api.open-meteo.com" in str(request.url)
        assert "forecast_days=7" in str(request.url)
        return httpx.Response(
            200,
            json={
                "latitude": 18.52,
                "longitude": 73.86,
                "timezone": "Asia/Kolkata",
                "current": {
                    "temperature_2m": 27.4,
                    "apparent_temperature": 28.1,
                    "relative_humidity_2m": 54,
                    "wind_speed_10m": 11.2,
                    "weather_code": 1,
                    "is_day": 1,
                },
                "daily": {
                    "time": [f"2026-12-0{i}" for i in range(1, 8)],
                    "weather_code": [0, 1, 2, 3, 61, 80, 0],
                    "temperature_2m_max": [30, 31, 29, 28, 27, 28, 30],
                    "temperature_2m_min": [18, 19, 18, 17, 17, 18, 19],
                },
            },
        )

    client = OpenMeteoClient(transport=httpx.MockTransport(handler))
    data = asyncio.run(client.get_weather_by_coords(18.52, 73.86))

    assert data["latitude"] == 18.52
    assert data["longitude"] == 73.86
    assert data["current"]["temperature_c"] == 27.4
    assert data["current"]["wind_speed_kmh"] == 11.2
    assert data["current"]["condition"] == "Mainly clear"
    assert len(data["daily_forecast"]) == 7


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


def test_timeout_raises_weather_timeout_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("Request timed out", request=request)

    client = OpenMeteoClient(transport=httpx.MockTransport(handler))
    with pytest.raises(WeatherTimeoutError):
        asyncio.run(client.get_weather_by_coords(18.52, 73.86))


def test_invalid_json_and_missing_current_raise_invalid_response() -> None:
    def invalid_json(_: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text="not-json")

    client_bad_json = OpenMeteoClient(transport=httpx.MockTransport(invalid_json))
    with pytest.raises(InvalidWeatherResponseError):
        asyncio.run(client_bad_json.search_cities("Pune"))

    def missing_current(_: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"latitude": 18.52})

    client_missing_current = OpenMeteoClient(transport=httpx.MockTransport(missing_current))
    with pytest.raises(InvalidWeatherResponseError):
        asyncio.run(client_missing_current.get_weather_by_coords(18.52, 73.86))
