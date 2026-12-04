# Serves Jinja2 HTML dashboard pages for SkyCast.

from pathlib import Path
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import SavedCity, SearchHistory
from app.routers.api import get_cached_weather

BASE_DIR = Path(__file__).resolve().parent.parent
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))

router = APIRouter(tags=["pages"])


@router.get("/", response_class=HTMLResponse)
async def dashboard(
    request: Request,
    city: str | None = None,
    db: Session = Depends(get_db),
) -> HTMLResponse:
    """Render the SkyCast weather dashboard using Jinja2 templates."""
    cities = db.query(SavedCity).order_by(SavedCity.name.asc()).all()
    india_cities = [c for c in cities if c.region == "India"]
    world_cities = [c for c in cities if c.region != "India"]

    selected_city = (city or (cities[0].name if cities else "Mumbai")).strip()
    weather = None
    error_message = None

    try:
        weather = await get_cached_weather(selected_city, db=db)
    except HTTPException as exc:
        error_message = str(exc.detail)

    recent_history = (
        db.query(SearchHistory)
        .order_by(SearchHistory.searched_at.desc(), SearchHistory.id.desc())
        .limit(5)
        .all()
    )

    return templates.TemplateResponse(
        request=request,
        name="index.html",
        context={
            "title": "SkyCast — Weather Dashboard",
            "selected_city": selected_city,
            "weather": weather,
            "error_message": error_message,
            "india_cities": india_cities,
            "world_cities": world_cities,
            "recent_history": recent_history,
        },
    )
