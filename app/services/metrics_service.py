import threading


class MetricsService:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._counters = {
            "suggest_requests": 0,
            "cache_hits": 0,
            "cache_misses": 0,
            "search_events": 0,
            "admin_updates": 0,
            "trie_rebuilds": 0,
            "trending_requests": 0,
        }

    def increment(self, name: str, amount: int = 1) -> None:
        with self._lock:
            self._counters[name] = self._counters.get(name, 0) + amount

    def snapshot(self) -> dict[str, int]:
        with self._lock:
            return dict(self._counters)

    def reset(self) -> None:
        with self._lock:
            for key in self._counters:
                self._counters[key] = 0


metrics = MetricsService()
