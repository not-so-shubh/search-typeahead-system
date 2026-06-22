import time

from app.services.cache_service import InMemoryTTLCache, RedisCacheService


class FakeRedisClient:
    def __init__(self) -> None:
        self.values: dict[str, str] = {}
        self.expirations: dict[str, int] = {}

    def get(self, key: str) -> str | None:
        return self.values.get(key)

    def setex(self, key: str, ttl_seconds: int, value: str) -> None:
        self.values[key] = value
        self.expirations[key] = ttl_seconds

    def delete(self, *keys: str) -> None:
        for key in keys:
            self.values.pop(key, None)
            self.expirations.pop(key, None)

    def scan_iter(self, match: str):
        prefix = match.removesuffix("*")
        for key in list(self.values):
            if key.startswith(prefix):
                yield key


def test_set_and_get_cache_value() -> None:
    cache = InMemoryTTLCache()
    cache.set("suggest:iph:5", [{"text": "iphone", "score": 0.98}], ttl_seconds=5)

    assert cache.get("suggest:iph:5") == [{"text": "iphone", "score": 0.98}]


def test_ttl_expiration() -> None:
    cache = InMemoryTTLCache()
    cache.set("short", "value", ttl_seconds=0.01)

    time.sleep(0.02)

    assert cache.get("short") is None


def test_clear_cache() -> None:
    cache = InMemoryTTLCache()
    cache.set("a", 1, ttl_seconds=5)
    cache.set("b", 2, ttl_seconds=5)

    cache.clear()

    assert cache.get("a") is None
    assert cache.get("b") is None


def test_redis_cache_set_get_and_delete() -> None:
    fake_client = FakeRedisClient()
    cache = RedisCacheService(client=fake_client, namespace="test")

    cache.set("suggest:git:5", [{"text": "github", "score": 0.9}], ttl_seconds=30)

    assert cache.get("suggest:git:5") == [{"text": "github", "score": 0.9}]
    assert fake_client.expirations["test:suggest:git:5"] == 30

    cache.delete("suggest:git:5")

    assert cache.get("suggest:git:5") is None


def test_redis_cache_clear_only_namespace() -> None:
    fake_client = FakeRedisClient()
    cache = RedisCacheService(client=fake_client, namespace="typeahead")
    cache.set("suggest:iph:5", [{"text": "iphone", "score": 0.95}], ttl_seconds=30)
    fake_client.values["other:key"] = "keep"

    cache.clear()

    assert cache.get("suggest:iph:5") is None
    assert fake_client.values["other:key"] == "keep"
