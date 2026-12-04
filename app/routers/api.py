# Defines REST API endpoints under /api for weather, saved cities, and history.

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import SavedCity, SearchHistory
from app.schemas import CityCreate, CityOut, HistoryOut, WeatherData
from app.services.cache import weather_cache
from app.services.weather_client import CityNotFoundError, WeatherAPIError, weather_client

router = APIRouter(prefix="/api", tags=["api"])


async def get_cached_weather(city_name: str, db: Session | None = None) -> WeatherData:
    """Return cached weather if fresh, otherwise fetch from Open-Meteo and cache it."""
    cleaned = city_name.strip()
    if not cleaned:
        raise HTTPException(status_code=400, detail="City name cannot be empty.")

    cached = weather_cache.get(cleaned)
    if cached is not None:
        return cached.model_copy(update={"cached": True})

    try:
        fresh = await weather_client.get_weather_for_city(cleaned)
    except CityNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except WeatherAPIError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    weather_cache.set(cleaned, fresh)
    if fresh.city.lower() != cleaned.lower():
        weather_cache.set(fresh.city, fresh)

    if db is not None:
        db.add(
            SearchHistory(
                city_name=fresh.city,
                temperature_c=fresh.temperature_c,
                condition=fresh.condition,
            )
        )
        db.commit()

    return fresh


@router.get("/weather", response_model=WeatherData)
async def read_weather(
    city: str = Query(..., min_length=1, description="City name to look up"),
    db: Session = Depends(get_db),
) -> WeatherData:
    """Fetch current weather and 5-day forecast for a given city."""
    return await get_cached_weather(city, db=db)


@router.get("/cities", response_model=list[CityOut])
def list_cities(db: Session = Depends(get_db)) -> list[SavedCity]:
    """List all saved Indian and world cities."""
    return db.query(SavedCity).order_by(SavedCity.region.asc(), SavedCity.name.asc()).all()


@router.post("/cities", response_model=CityOut, status_code=status.HTTP_201_CREATED)
def create_city(payload: CityCreate, db: Session = Depends(get_db)) -> SavedCity:
    """Save a new city to the SkyCast dashboard."""
    existing = (
        db.query(SavedCity)
        .filter(func.lower(SavedCity.name) == payload.name.lower())
        .first()
    )
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"City '{payload.name}' is already saved.",
        )

    region = "India" if payload.region.strip().lower() == "india" else "World"
    city = SavedCity(
        name=payload.name,
        country=payload.country.strip(),
        region=region,
        latitude=payload.latitude,
        longitude=payload.longitude,
    )
    db.add(city)
    db.commit()
    db.refresh(city)
    return city


@router.delete("/cities/{city_id}")
def delete_city(city_id: int, db: Session = Depends(get_db)) -> dict[str, int]:
    """Delete a saved city by its database ID."""
    city = db.query(SavedCity).filter(SavedCity.id == city_id).first()
    if city is None:
        raise HTTPException(status_code=404, detail="Saved city not found.")
    db.delete(city)
    db.commit()
    return {"deleted": city_id}


@router.get("/history", response_model=list[HistoryOut])
def list_history(db: Session = Depends(get_db)) -> list[SearchHistory]:
    """Return the 10 most recent weather searches."""
    return (
        db.query(SearchHistory)
        .order_by(SearchHistory.searched_at.desc(), SearchHistory.id.desc())
        .limit(10)
        .all()
    )
