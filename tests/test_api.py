# Tests FastAPI health, /docs, city search, coordinate weather, SQLite CRUD, and cache.

from collections.abc import Generator
from pathlib import Path
from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.database import Base, get_db
from app.main import app
from app.models import Favourite, SavedCity, Search
from app.schemas import DailyForecast, WeatherData
from app.services.cache import weather_cache
from app.services.weather_client import CityNotFoundError, WeatherTimeoutError, weather_client


@pytest.fixture()
def client(tmp_path: Path) -> Generator[TestClient, None, None]:
    """Provide a TestClient backed by an isolated temporary SQLite database."""
    db_path = tmp_path / "test_skycast.db"
    test_engine = create_engine(
        f"sqlite:///{db_path}",
        connect_args={"check_same_thread": False},
    )
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=test_engine)
    Base.metadata.create_all(bind=test_engine)

    with TestingSessionLocal() as db:
        db.add(SavedCity(name="Mumbai", country="India", region="India", latitude=19.076, longitude=72.8777))
        db.add(SavedCity(name="London", country="United Kingdom", region="World", latitude=51.5074, longitude=-0.1278))
        db.commit()

    def override_get_db() -> Generator[Session, None, None]:
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    weather_cache.clear()
    app.dependency_overrides[get_db] = override_get_db

    with TestClient(app) as test_client:
        yield test_client

    app.dependency_overrides.clear()
    weather_cache.clear()
    test_engine.dispose()


def _sample_weather(city: str = "Mumbai") -> WeatherData:
    return WeatherData(
        city=city,
        country="India",
        latitude=19.076,
        longitude=72.8777,
        temperature_c=30.0,
        feels_like_c=32.5,
        humidity_percent=65,
        wind_speed_kmh=12.0,
        weather_code=1,
        condition="Mainly clear",
        is_day=True,
        cached=False,
        forecast=[
            DailyForecast(
                date="2026-12-04",
                temp_max_c=31.0,
                temp_min_c=24.0,
                weather_code=1,
                condition="Mainly clear",
            )
        ],
    )


def test_health_endpoint(client: TestClient) -> None:
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_docs_and_openapi_endpoints(client: TestClient) -> None:
    docs_resp = client.get("/docs")
    assert docs_resp.status_code == 200

    schema_resp = client.get("/openapi.json")
    assert schema_resp.status_code == 200
    paths = schema_resp.json()["paths"]
    assert "/api/cities/search" in paths
    assert "/api/weather" in paths


def test_search_cities_endpoint(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def fake_search(name: str, count: int = 5) -> list[dict]:
        assert name == "Pune"
        assert count == 5
        return [
            {
                "name": "Pune",
                "country": "India",
                "latitude": 18.51957,
                "longitude": 73.85535,
            }
        ]

    monkeypatch.setattr(weather_client, "search_cities", fake_search)

    resp = client.get("/api/cities/search", params={"name": "Pune"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["query"] == "Pune"
    assert body["count"] == 1
    assert body["results"][0]["name"] == "Pune"
    assert body["results"][0]["country"] == "India"
    assert body["results"][0]["latitude"] == 18.51957
    assert body["results"][0]["longitude"] == 73.85535

    blank_resp = client.get("/api/cities/search", params={"name": "   "})
    assert blank_resp.status_code == 422


def test_weather_by_coords_endpoint(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    call_count = 0

    async def fake_coords_weather(latitude: float, longitude: float, forecast_days: int = 7) -> dict:
        nonlocal call_count
        call_count += 1
        assert forecast_days == 7
        return {
            "latitude": latitude,
            "longitude": longitude,
            "timezone": "Asia/Kolkata",
            "current": {
                "temperature_c": 26.5,
                "feels_like_c": 27.0,
                "humidity_percent": 50,
                "wind_speed_kmh": 9.8,
                "weather_code": 0,
                "condition": "Clear sky",
                "is_day": True,
            },
            "daily_forecast": [
                {
                    "date": f"2026-12-0{i}",
                    "temp_max_c": 30.0,
                    "temp_min_c": 18.0,
                    "weather_code": 0,
                    "condition": "Clear sky",
                }
                for i in range(1, 8)
            ],
        }

    monkeypatch.setattr(weather_client, "get_weather_by_coords", fake_coords_weather)

    first = client.get("/api/weather", params={"lat": 18.52, "lon": 73.86})
    assert first.status_code == 200
    payload = first.json()
    assert payload["cached"] is False
    assert payload["current"]["temperature_c"] == 26.5
    assert payload["current"]["wind_speed_kmh"] == 9.8
    assert payload["current"]["condition"] == "Clear sky"
    assert len(payload["daily_forecast"]) == 7
    assert call_count == 1

    second = client.get("/api/weather", params={"lat": 18.52, "lon": 73.86})
    assert second.status_code == 200
    assert second.json()["cached"] is True
    assert call_count == 1


def test_weather_by_coords_validation_and_timeout(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert client.get("/api/weather", params={"lat": 120.0, "lon": 73.86}).status_code == 422
    assert client.get("/api/weather", params={"lat": 18.52}).status_code == 422
    assert client.get("/api/weather").status_code == 422

    async def fake_timeout(latitude: float, longitude: float, forecast_days: int = 7) -> dict:
        raise WeatherTimeoutError("Forecast request timed out.")

    monkeypatch.setattr(weather_client, "get_weather_by_coords", fake_timeout)
    resp = client.get("/api/weather", params={"lat": 18.52, "lon": 73.86})
    assert resp.status_code == 504


def test_cities_crud_flow(client: TestClient) -> None:
    list_resp = client.get("/api/cities")
    assert list_resp.status_code == 200
    names = [item["name"] for item in list_resp.json()]
    assert "Mumbai" in names
    assert "London" in names

    create_resp = client.post(
        "/api/cities",
        json={"name": "Jaipur", "country": "India", "region": "India"},
    )
    assert create_resp.status_code == 201
    created = create_resp.json()
    assert created["name"] == "Jaipur"
    assert created["region"] == "India"

    dup_resp = client.post(
        "/api/cities",
        json={"name": "jaipur", "country": "India", "region": "India"},
    )
    assert dup_resp.status_code == 409

    del_resp = client.delete(f"/api/cities/{created['id']}")
    assert del_resp.status_code == 200
    assert del_resp.json() == {"deleted": created["id"]}


def test_weather_endpoint_uses_10_minute_cache(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    call_count = 0

    async def fake_get_weather(city_name: str) -> WeatherData:
        nonlocal call_count
        call_count += 1
        return _sample_weather(city=city_name)

    monkeypatch.setattr(weather_client, "get_weather_for_city", fake_get_weather)

    first = client.get("/api/weather", params={"city": "Mumbai"})
    assert first.status_code == 200
    assert first.json()["cached"] is False
    assert call_count == 1

    second = client.get("/api/weather", params={"city": "Mumbai"})
    assert second.status_code == 200
    assert second.json()["cached"] is True
    assert call_count == 1


def test_weather_endpoint_city_not_found(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def fake_missing(_: str) -> WeatherData:
        raise CityNotFoundError("City 'Unknown' was not found.")

    monkeypatch.setattr(weather_client, "get_weather_for_city", fake_missing)

    response = client.get("/api/weather", params={"city": "Unknown"})
    assert response.status_code == 404


def test_dashboard_html_page(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def fake_get_weather(city_name: str) -> WeatherData:
        return _sample_weather(city=city_name)

    monkeypatch.setattr(weather_client, "get_weather_for_city", fake_get_weather)

    response = client.get("/?city=Mumbai")
    assert response.status_code == 200
    assert "SkyCast" in response.text
    assert "Mumbai" in response.text
    assert "Mainly clear" in response.text


def test_favourites_crud_and_duplicate_prevention(client: TestClient) -> None:
    add_resp = client.post(
        "/api/favourites",
        json={
            "name": "Pune",
            "country": "India",
            "latitude": 18.51957,
            "longitude": 73.85535,
        },
    )
    assert add_resp.status_code == 201
    created = add_resp.json()
    assert created["name"] == "Pune"
    assert created["country"] == "India"
    assert created["latitude"] == 18.51957
    assert created["longitude"] == 73.85535
    assert "added_at" in created

    list_resp = client.get("/api/favourites")
    assert list_resp.status_code == 200
    favourites = list_resp.json()
    assert len(favourites) == 1
    assert favourites[0]["name"] == "Pune"

    dup_resp = client.post(
        "/api/favourites",
        json={
            "name": "pune",
            "country": "India",
            "latitude": 18.51957,
            "longitude": 73.85535,
        },
    )
    assert dup_resp.status_code == 409

    del_resp = client.delete(f"/api/favourites/{created['id']}")
    assert del_resp.status_code == 200
    assert del_resp.json() == {"deleted": created["id"]}

    assert client.get("/api/favourites").json() == []
    assert client.delete(f"/api/favourites/{created['id']}").status_code == 404


def test_city_search_saves_and_caps_history_to_latest_20(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def fake_search(name: str, count: int = 5) -> list[dict]:
        return [
            {
                "name": name,
                "country": "India",
                "latitude": 18.52,
                "longitude": 73.86,
            }
        ]

    monkeypatch.setattr(weather_client, "search_cities", fake_search)

    for i in range(1, 26):
        resp = client.get("/api/cities/search", params={"name": f"City{i}"})
        assert resp.status_code == 200

    history_resp = client.get("/api/history")
    assert history_resp.status_code == 200
    history = history_resp.json()
    assert len(history) == 20
    assert [item["query"] for item in history] == [f"City{i}" for i in range(25, 5, -1)]

    # Verify the underlying searches table only kept 20 rows (older rows deleted).
    db_gen = app.dependency_overrides[get_db]()
    db = next(db_gen)
    try:
        assert db.query(Search).count() == 20
        assert db.query(Favourite).count() == 0
    finally:
        db_gen.close()


def test_sqlite_data_survives_restart(tmp_path: Path) -> None:
    db_path = tmp_path / "persistent_skycast.db"
    db_url = f"sqlite:///{db_path}"

    engine_one = create_engine(db_url, connect_args={"check_same_thread": False})
    SessionOne = sessionmaker(autocommit=False, autoflush=False, bind=engine_one)
    Base.metadata.create_all(bind=engine_one)

    def override_one() -> Generator[Session, None, None]:
        db = SessionOne()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_one
    with TestClient(app) as client_one:
        resp = client_one.post(
            "/api/favourites",
            json={"name": "Jaipur", "country": "India", "latitude": 26.91, "longitude": 75.79},
        )
        assert resp.status_code == 201
    app.dependency_overrides.clear()
    engine_one.dispose()

    # Simulate application restart with a fresh engine and session factory on the same file.
    engine_two = create_engine(db_url, connect_args={"check_same_thread": False})
    SessionTwo = sessionmaker(autocommit=False, autoflush=False, bind=engine_two)

    def override_two() -> Generator[Session, None, None]:
        db = SessionTwo()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_two
    try:
        with TestClient(app) as client_two:
            favs = client_two.get("/api/favourites").json()
            assert len(favs) == 1
            assert favs[0]["name"] == "Jaipur"
    finally:
        app.dependency_overrides.clear()
        engine_two.dispose()
