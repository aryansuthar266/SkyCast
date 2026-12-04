# Implements a 10-minute in-memory TTL cache for weather responses.

import time
from typing import Any

from app.config import settings


class WeatherCache:
    """Stores weather lookups in memory and expires entries after ttl_seconds."""

    def __init__(self, ttl_seconds: int = 600) -> None:
        self.ttl_seconds = ttl_seconds
        self._store: dict[str, tuple[float, Any]] = {}

    @staticmethod
    def _normalize_key(city: str) -> str:
        return city.strip().lower()

    def get(self, city: str) -> Any | None:
        """Return cached value if present and unexpired, else None."""
        key = self._normalize_key(city)
        entry = self._store.get(key)
        if entry is None:
            return None

        expires_at, value = entry
        if time.monotonic() >= expires_at:
            del self._store[key]
            return None
        return value

    def set(self, city: str, value: Any) -> None:
        """Store a value with an expiration timestamp."""
        key = self._normalize_key(city)
        expires_at = time.monotonic() + self.ttl_seconds
        self._store[key] = (expires_at, value)

    def delete(self, city: str) -> None:
        """Remove a single city from the cache if it exists."""
        key = self._normalize_key(city)
        self._store.pop(key, None)

    def clear(self) -> None:
        """Remove all cached weather entries."""
        self._store.clear()

    def __len__(self) -> int:
        return len(self._store)


weather_cache = WeatherCache(ttl_seconds=settings.cache_ttl_seconds)
