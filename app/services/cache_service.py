import copy
import json
import logging
import threading
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any

from app.config import settings

logger = logging.getLogger(__name__)


@dataclass
class CacheEntry:
    value: Any
    expires_at: float


class CacheService(ABC):
    @abstractmethod
    def get(self, key: str) -> Any | None:
        raise NotImplementedError

    @abstractmethod
    def set(self, key: str, value: Any, ttl_seconds: int | float) -> None:
        raise NotImplementedError

    @abstractmethod
    def delete(self, key: str) -> None:
        raise NotImplementedError

    @abstractmethod
    def clear(self) -> None:
        raise NotImplementedError


class InMemoryCacheService(CacheService):
    """Small Redis-like local cache used by the demo app."""

    def __init__(self) -> None:
        self._store: dict[str, CacheEntry] = {}
        self._lock = threading.Lock()

    def get(self, key: str) -> Any | None:
        now = time.monotonic()
        with self._lock:
            entry = self._store.get(key)
            if entry is None:
                return None
            if entry.expires_at <= now:
                self._store.pop(key, None)
                return None
            return copy.deepcopy(entry.value)

    def set(self, key: str, value: Any, ttl_seconds: int | float) -> None:
        with self._lock:
            self._store[key] = CacheEntry(
                value=copy.deepcopy(value),
                expires_at=time.monotonic() + float(ttl_seconds),
            )

    def delete(self, key: str) -> None:
        with self._lock:
            self._store.pop(key, None)

    def clear(self) -> None:
        with self._lock:
            self._store.clear()


class RedisCacheService(CacheService):
    """Redis-backed cache with JSON values and scoped key clearing."""

    def __init__(
        self,
        redis_url: str = settings.redis_url,
        namespace: str = "typeahead",
        client: Any | None = None,
    ) -> None:
        self.namespace = namespace
        if client is not None:
            self.client = client
            return

        try:
            import redis
        except ImportError as exc:
            raise RuntimeError(
                "CACHE_BACKEND=redis requires the 'redis' package. "
                "Install requirements.txt first."
            ) from exc

        self.client = redis.Redis.from_url(redis_url, decode_responses=True)

    def get(self, key: str) -> Any | None:
        value = self.client.get(self._key(key))
        if value is None:
            return None
        if isinstance(value, bytes):
            value = value.decode("utf-8")
        return json.loads(value)

    def set(self, key: str, value: Any, ttl_seconds: int | float) -> None:
        self.client.setex(self._key(key), int(ttl_seconds), json.dumps(value))

    def delete(self, key: str) -> None:
        self.client.delete(self._key(key))

    def clear(self) -> None:
        keys = list(self.client.scan_iter(match=f"{self.namespace}:*"))
        if keys:
            self.client.delete(*keys)

    def _key(self, key: str) -> str:
        return f"{self.namespace}:{key}"


def build_cache_service() -> CacheService:
    backend = settings.cache_backend.strip().lower()
    if backend == "redis":
        logger.info("Using Redis cache backend url=%s", settings.redis_url)
        return RedisCacheService(redis_url=settings.redis_url)
    if backend not in {"memory", "inmemory", "in-memory"}:
        logger.warning("Unknown CACHE_BACKEND=%s; falling back to memory", backend)
    return InMemoryCacheService()


# Backward-compatible name used by older tests/imports.
InMemoryTTLCache = InMemoryCacheService

cache = build_cache_service()
