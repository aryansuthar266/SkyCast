    # Entry point that creates the FastAPI application, mounts static files, and registers routes.

from contextlib import asynccontextmanager
from pathlib import Path
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from app.config import settings
from app.database import init_db
from app.routers import api, pages
from app.schemas import HealthResponse

BASE_DIR = Path(__file__).resolve().parent


@asynccontextmanager
async def lifespan(_: FastAPI):
    """Initialize SQLite tables and default cities on application startup."""
    init_db()
    yield


app = FastAPI(
    title=settings.app_name,
    description="Weather dashboard for Indian and world cities powered by Open-Meteo.",
    version="1.0.0",
    lifespan=lifespan,
)

app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")


@app.get("/health", response_model=HealthResponse, tags=["health"])
def health_check() -> HealthResponse:
    """Return service health status."""
    return HealthResponse(status="ok")


app.include_router(pages.router)
app.include_router(api.router)
