# Tests FastAPI health, Jinja2 dashboard page, SQLite city endpoints, and weather cache.

from collections.abc import Generator
from pathlib import Path
from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.database import Base, get_db
from app.main import app
from app.models import SavedCity
from app.schemas import DailyForecast, WeatherData
from app.services.cache import weather_cache
from app.services.weather_client import CityNotFoundError, weather_client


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
