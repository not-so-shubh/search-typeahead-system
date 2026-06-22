import argparse
import json
import statistics
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass


@dataclass(frozen=True)
class RequestResult:
    latency_ms: float
    ok: bool


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Benchmark /suggest latency.")
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--requests", type=int, default=100)
    parser.add_argument("--concurrency", type=int, default=10)
    parser.add_argument("--queries", default="iph,git,mac,lap,hea")
    return parser.parse_args()


def request_suggest(base_url: str, query: str) -> RequestResult:
    params = urllib.parse.urlencode({"q": query, "limit": 5})
    url = f"{base_url.rstrip('/')}/suggest?{params}"
    start = time.perf_counter()
    try:
        with urllib.request.urlopen(url, timeout=10) as response:
            response.read()
            ok = 200 <= response.status < 300
    except Exception:
        ok = False
    latency_ms = (time.perf_counter() - start) * 1000
    return RequestResult(latency_ms=latency_ms, ok=ok)


def fetch_metrics(base_url: str) -> dict[str, int] | None:
    try:
        with urllib.request.urlopen(f"{base_url.rstrip('/')}/metrics", timeout=5) as response:
            return json.loads(response.read().decode("utf-8"))
    except Exception:
        return None


def percentile(values: list[float], percent: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = min(len(ordered) - 1, int(round((percent / 100) * (len(ordered) - 1))))
    return ordered[index]


def cache_hit_ratio(before: dict[str, int] | None, after: dict[str, int] | None) -> float | None:
    if before is None or after is None:
        return None
    hits = after.get("cache_hits", 0) - before.get("cache_hits", 0)
    misses = after.get("cache_misses", 0) - before.get("cache_misses", 0)
    total = hits + misses
    if total <= 0:
        return None
    return hits / total


def main() -> int:
    args = parse_args()
    queries = [query.strip() for query in args.queries.split(",") if query.strip()]
    if not queries:
        raise SystemExit("--queries must contain at least one query")
    if args.requests < 1:
        raise SystemExit("--requests must be at least 1")
    if args.concurrency < 1:
        raise SystemExit("--concurrency must be at least 1")

    before_metrics = fetch_metrics(args.base_url)
    planned_queries = [queries[index % len(queries)] for index in range(args.requests)]

    started = time.perf_counter()
    with ThreadPoolExecutor(max_workers=args.concurrency) as executor:
        futures = [
            executor.submit(request_suggest, args.base_url, query)
            for query in planned_queries
        ]
        results = [future.result() for future in as_completed(futures)]
    total_seconds = time.perf_counter() - started

    latencies = [result.latency_ms for result in results]
    success_count = sum(1 for result in results if result.ok)
    after_metrics = fetch_metrics(args.base_url)
    hit_ratio = cache_hit_ratio(before_metrics, after_metrics)

    print("Benchmark complete.")
    print(f"Base URL: {args.base_url.rstrip('/')}")
    print(f"Requests: {args.requests}")
    print(f"Concurrency: {args.concurrency}")
    print(f"Successful responses: {success_count}")
    print(f"Failed responses: {len(results) - success_count}")
    print(f"Throughput: {len(results) / total_seconds:.2f} req/s")
    print(f"Average latency: {statistics.mean(latencies):.2f} ms")
    print(f"p50 latency: {percentile(latencies, 50):.2f} ms")
    print(f"p95 latency: {percentile(latencies, 95):.2f} ms")
    print(f"p99 latency: {percentile(latencies, 99):.2f} ms")
    if hit_ratio is None:
        print("Cache hit ratio: unavailable")
    else:
        print(f"Cache hit ratio: {hit_ratio:.2%}")
    return 0 if success_count == len(results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
