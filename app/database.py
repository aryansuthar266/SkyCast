# Configures the SQLAlchemy engine, session factory, and SQLite initialization.

from collections.abc import Generator
from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import settings


class Base(DeclarativeBase):
    """Base class for all SQLAlchemy ORM models."""


connect_args = {"check_same_thread": False} if settings.database_url.startswith("sqlite") else {}

engine = create_engine(settings.database_url, connect_args=connect_args)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def get_db() -> Generator[Session, None, None]:
    """Yield a database session per request and close it afterward."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db() -> None:
    """Create all database tables and seed default Indian and world cities if empty."""
    from app.models import SavedCity  # noqa: F401
    from app.models import SearchHistory  # noqa: F401

    Base.metadata.create_all(bind=engine)

    with SessionLocal() as db:
        if db.query(SavedCity).count() == 0:
            default_cities = [
                SavedCity(name="Mumbai", country="India", region="India", latitude=19.0760, longitude=72.8777),
                SavedCity(name="Delhi", country="India", region="India", latitude=28.6139, longitude=77.2090),
                SavedCity(name="Bengaluru", country="India", region="India", latitude=12.9716, longitude=77.5946),
                SavedCity(name="Chennai", country="India", region="India", latitude=13.0827, longitude=80.2707),
                SavedCity(name="London", country="United Kingdom", region="World", latitude=51.5074, longitude=-0.1278),
                SavedCity(name="New York", country="United States", region="World", latitude=40.7128, longitude=-74.0060),
                SavedCity(name="Tokyo", country="Japan", region="World", latitude=35.6762, longitude=139.6503),
            ]
            db.add_all(default_cities)
            db.commit()
