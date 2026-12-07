# Defines REST API endpoints under /api for city search, weather, favourites, cities, and history.

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Favourite, SavedCity, Search, SearchHistory
from app.schemas import (
    CityCreate,
    CityOut,
    CitySearchResponse,
    CitySearchResult,
    CompleteWeatherResponse,
    FavouriteCreate,
    FavouriteOut,
    SearchOut,
    WeatherData,
)
from app.services.cache import weather_cache
from app.services.weather_client import (
    CityNotFoundError,
    WeatherAPIError,
    WeatherTimeoutError,
    weather_client,
)

MAX_SEARCH_HISTORY = 20

router = APIRouter(prefix="/api", tags=["api"])


def _save_search_query(db: Session, query: str) -> None:
    """Persist a search query and automatically prune searches older than the latest 20."""
    db.add(Search(query=query))
    db.flush()

    latest_ids = [
        row[0]
        for row in db.query(Search.id)
        .order_by(Search.searched_at.desc(), Search.id.desc())
        .limit(MAX_SEARCH_HISTORY)
        .all()
    ]
    if latest_ids:
        db.query(Search).filter(Search.id.notin_(latest_ids)).delete(synchronize_session=False)
    db.commit()


async def get_cached_weather(city_name: str, db: Session | None = None) -> WeatherData:
    """Return cached city weather if fresh, otherwise fetch from Open-Meteo and cache it."""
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
    except WeatherTimeoutError as exc:
        raise HTTPException(status_code=504, detail=str(exc)) from exc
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


async def get_cached_weather_by_coords(latitude: float, longitude: float) -> CompleteWeatherResponse:
    """Return cached coordinate weather if fresh, otherwise fetch 7-day forecast."""
    cache_key = f"coords:{latitude:.4f},{longitude:.4f}"
    cached = weather_cache.get(cache_key)
    if cached is not None:
        return cached.model_copy(update={"cached": True})

    try:
        raw_weather = await weather_client.get_weather_by_coords(
            latitude=latitude,
            longitude=longitude,
            forecast_days=7,
        )
    except WeatherTimeoutError as exc:
        raise HTTPException(status_code=504, detail=str(exc)) from exc
    except WeatherAPIError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    validated = CompleteWeatherResponse(**raw_weather)
    weather_cache.set(cache_key, validated)
    return validated


@router.get("/cities/search", response_model=CitySearchResponse)
async def search_cities(
    name: str = Query(..., min_length=1, description="City name to search"),
    count: int = Query(5, ge=1, le=20, description="Maximum number of matching cities"),
    db: Session = Depends(get_db),
) -> CitySearchResponse:
    """Search for matching cities and record the search query in SQLite."""
    cleaned = name.strip()
    if not cleaned:
        raise HTTPException(status_code=422, detail="Query parameter 'name' cannot be blank.")

    try:
        raw_results = await weather_client.search_cities(cleaned, count=count)
    except WeatherTimeoutError as exc:
        raise HTTPException(status_code=504, detail=str(exc)) from exc
    except WeatherAPIError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    _save_search_query(db, cleaned)

    results = [CitySearchResult(**item) for item in raw_results]
    return CitySearchResponse(query=cleaned, count=len(results), results=results)


@router.get("/weather", response_model=CompleteWeatherResponse | WeatherData)
async def read_weather(
    lat: float | None = Query(default=None, ge=-90.0, le=90.0, description="Latitude (-90 to 90)"),
    lon: float | None = Query(default=None, ge=-180.0, le=180.0, description="Longitude (-180 to 180)"),
    city: str | None = Query(default=None, min_length=1, description="City name to look up"),
    db: Session = Depends(get_db),
) -> CompleteWeatherResponse | WeatherData:
    """Fetch current weather and 7-day forecast by coordinates (lat/lon) or city name."""
    if lat is not None and lon is not None:
        return await get_cached_weather_by_coords(lat, lon)
    if (lat is not None) != (lon is not None):
        raise HTTPException(
            status_code=422,
            detail="Both 'lat' and 'lon' query parameters must be provided together.",
        )
    if city is not None:
        return await get_cached_weather(city, db=db)

    raise HTTPException(
        status_code=422,
        detail="Provide either 'lat' and 'lon' or 'city' query parameter.",
    )


@router.get("/favourites", response_model=list[FavouriteOut])
def list_favourites(db: Session = Depends(get_db)) -> list[Favourite]:
    """List all saved favourite cities ordered by most recently added."""
    return (
        db.query(Favourite)
        .order_by(Favourite.added_at.desc(), Favourite.id.desc())
        .all()
    )


@router.post("/favourites", response_model=FavouriteOut, status_code=status.HTTP_201_CREATED)
def create_favourite(payload: FavouriteCreate, db: Session = Depends(get_db)) -> Favourite:
    """Add a favourite city to SQLite while preventing duplicates."""
    existing = (
        db.query(Favourite)
        .filter(func.lower(Favourite.name) == payload.name.lower())
        .first()
    )
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"City '{payload.name}' is already in favourites.",
        )

    favourite = Favourite(
        name=payload.name,
        country=payload.country.strip(),
        latitude=payload.latitude,
        longitude=payload.longitude,
    )
    db.add(favourite)
    db.commit()
    db.refresh(favourite)
    return favourite


@router.delete("/favourites/{favourite_id}")
def delete_favourite(favourite_id: int, db: Session = Depends(get_db)) -> dict[str, int]:
    """Remove a favourite city by its database ID."""
    favourite = db.query(Favourite).filter(Favourite.id == favourite_id).first()
    if favourite is None:
        raise HTTPException(status_code=404, detail="Favourite city not found.")
    db.delete(favourite)
    db.commit()
    return {"deleted": favourite_id}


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


@router.get("/history", response_model=list[SearchOut])
def list_history(db: Session = Depends(get_db)) -> list[Search]:
    """Return the latest 20 city search queries."""
    return (
        db.query(Search)
        .order_by(Search.searched_at.desc(), Search.id.desc())
        .limit(MAX_SEARCH_HISTORY)
        .all()
    )
