# Search Typeahead System

A complete FastAPI backend assignment project for Trie-backed search autocomplete. It supports prefix suggestions, ranked results, search event logging, trending suggestions, admin updates, cache-aware reads, batch refreshes, tests, seed data, and a small static frontend demo.

## Architecture

```text
User
 |
 v
Frontend Search Box
 |
 v
API Gateway / FastAPI
 |
 v
Suggestion Service
 |
 |---- Cache Service
 |
 |---- Trie Prefix Index
 |
 |---- Ranking Service
 |
 |---- Trending Service
 |
 v
Response
Offline Pipeline:
Search Logs / Product Catalog / Click Logs
 |
 v
Batch Update Script
 |
 v
Suggestion Database
 |
 v
Trie Rebuild
 |
 v
Updated Suggestions
```

## Features

- Prefix autocomplete using an in-memory Trie index.
- Ranking by search count, clicks, conversions, recency, and business boost.
- Cache abstraction with local in-memory TTL storage or Redis.
- Search event logging for analytics and trending calculations.
- Trending suggestions from recent search logs, with seeded fallback rows.
- Admin APIs for suggestion upserts and Trie rebuilds.
- ORCAS query-click dataset import for real autocomplete suggestions.
- Optional fuzzy matching for typo-tolerant fallback suggestions.
- Batch update script that aggregates search logs into suggestion counts.
- SQLite or PostgreSQL through SQLAlchemy ORM.
- FastAPI Swagger/OpenAPI docs.
- Pytest coverage for Trie, ranking, cache, and APIs.
- Optional plain HTML/JavaScript frontend at `/demo`.
- Optional React/Vite frontend in `frontend-react/`.

## Tech Stack

- Backend: Python, FastAPI
- ORM/database: SQLAlchemy, SQLite by default, PostgreSQL via `DATABASE_URL`
- Cache: in-memory TTL cache by default, Redis via `CACHE_BACKEND=redis`
- Tests: pytest, FastAPI TestClient
- API docs: FastAPI OpenAPI at `/docs`
- Frontend demos: plain HTML/CSS/JavaScript and React/Vite

## Project Structure

```text
search-typeahead-system/
├── app/
│   ├── main.py
│   ├── config.py
│   ├── database.py
│   ├── models.py
│   ├── schemas.py
│   ├── dependencies.py
│   ├── api/
│   ├── services/
│   └── utils/
├── scripts/
├── data/
├── frontend/
├── frontend-react/
├── tests/
├── DATASET.md
├── README.md
├── requirements.txt
├── .env.example
├── .gitignore
└── pyproject.toml
```

## Setup

### Simple Local Mode

This is the default path for assignment review and local development. It uses SQLite and the in-memory cache.

```bash
cd search-typeahead-system
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Keep these defaults in `.env`:

```text
DATABASE_URL=sqlite:///./typeahead.db
CACHE_BACKEND=memory
```

### Production-Like Local Mode

Docker Compose runs the backend with PostgreSQL and Redis:

```bash
docker compose up --build
```

The Compose backend uses:

```text
DATABASE_URL=postgresql+psycopg://typeahead:typeahead@postgres:5432/typeahead
CACHE_BACKEND=redis
REDIS_URL=redis://redis:6379/0
```

Seed data inside the running backend container:

```bash
docker compose exec backend python scripts/seed_data.py
```

If `data/orcas.tsv.gz` exists on the host, it is mounted into the backend container at `/app/data/orcas.tsv.gz`.

## Seed Data

Seed the SQLite database with 40 sample suggestions and demo trending rows:

```bash
python scripts/seed_data.py
```

The sample catalog lives in `data/sample_suggestions.json`.

## Dataset Sources

- Primary real dataset: ORCAS query-click dataset, imported from `data/orcas.tsv.gz`
- Local demo dataset: synthetic seed data in `data/sample_suggestions.json`

The synthetic dataset is kept for quick demos and tests. ORCAS is the real dataset source for larger, query-click-driven typeahead suggestions.

## Using ORCAS As The Dataset Source

The project can import the ORCAS query-click dataset from a gzipped TSV file. ORCAS rows are expected to contain:

```text
query_id    query_text    document_id    url
```

The importer maps ORCAS fields into the existing `suggestions` table:

- `query_text` becomes the autocomplete phrase.
- Repeated query rows become `search_count`.
- Unique clicked `document_id` values become `click_count` when `--track-unique-docs` is enabled.
- Without unique-document tracking, `click_count` defaults to row count for memory safety.
- `category` is set to `orcas`.
- `conversion_count` and `business_boost` default to `0`.

The ORCAS dataset can be large, so it is not committed to git. Place it here for local project use:

```bash
cp /mnt/data/orcas.tsv.gz data/orcas.tsv.gz
```

If your copy is elsewhere, pass the path explicitly:

```bash
python scripts/import_orcas.py --input /mnt/data/orcas.tsv.gz
```

Import a development-sized sample:

```bash
python scripts/import_orcas.py \
  --input data/orcas.tsv.gz \
  --max-rows 100000 \
  --min-count 2 \
  --top-n 50000
```

Import while counting unique clicked documents:

```bash
python scripts/import_orcas.py \
  --input data/orcas.tsv.gz \
  --max-rows 100000 \
  --track-unique-docs
```

The importer streams the gzipped file line by line, skips malformed rows, filters empty/very short/very long queries, recalculates scores, rebuilds the Trie, and clears cache entries through the Trie rebuild path.

For large imports, prefer the CLI script. The admin API below is useful for small local imports, but long-running imports should be handled as offline jobs.

## Run The API

```bash
uvicorn app.main:app --reload
```

Open:

- API health: `http://127.0.0.1:8000/health`
- Swagger docs: `http://127.0.0.1:8000/docs`
- Frontend demo: `http://127.0.0.1:8000/demo`

## Run Tests

```bash
pytest
```

## API Documentation

### `GET /suggest`

Returns ranked suggestions for a prefix.

Query parameters:

- `q`: required string prefix
- `limit`: optional result limit, default `5`, capped at `20`
- `fuzzy`: optional typo-tolerant fallback, default `false`

Example:

```bash
curl "http://127.0.0.1:8000/suggest?q=iph&limit=5"
```

Fuzzy fallback example:

```bash
curl "http://127.0.0.1:8000/suggest?q=iphnoe&limit=5&fuzzy=true"
```

Response:

```json
{
  "query": "iph",
  "suggestions": [
    {
      "text": "iphone",
      "score": 0.98
    }
  ],
  "source": "trie"
}
```

### `POST /search`

Records a search event.

```bash
curl -X POST "http://127.0.0.1:8000/search" \
  -H "Content-Type: application/json" \
  -d '{"user_id":"12345","query":"iphone case","selected_suggestion":"iphone case"}'
```

### `GET /trending`

Returns trending suggestions for a prefix. If no prefix is provided, it returns global trending suggestions.

```bash
curl "http://127.0.0.1:8000/trending?prefix=iph&limit=5"
```

### `POST /admin/update-suggestions`

Adds or updates suggestions. Requires `X-Admin-Token`.

```bash
curl -X POST "http://127.0.0.1:8000/admin/update-suggestions" \
  -H "Content-Type: application/json" \
  -H "X-Admin-Token: dev-admin-token" \
  -d '{
    "suggestions": [
      {
        "text": "iphone 16 pro",
        "category": "electronics",
        "search_count": 150000,
        "click_count": 60000,
        "conversion_count": 12000,
        "business_boost": 0.1
      }
    ]
  }'
```

### `POST /admin/rebuild-index`

Rebuilds the Trie from active suggestions in the database.

```bash
curl -X POST "http://127.0.0.1:8000/admin/rebuild-index" \
  -H "X-Admin-Token: dev-admin-token"
```

### `POST /admin/import-orcas`

Imports ORCAS suggestions from a gzipped TSV file. Requires `X-Admin-Token`.

This endpoint is mainly for small local imports. For large ORCAS imports, use `python scripts/import_orcas.py` instead.

```bash
curl -X POST "http://127.0.0.1:8000/admin/import-orcas" \
  -H "Content-Type: application/json" \
  -H "X-Admin-Token: dev-admin-token" \
  -d '{
    "input_path": "data/orcas.tsv.gz",
    "max_rows": 100000,
    "min_count": 2,
    "top_n": 50000,
    "track_unique_docs": false,
    "batch_size": 1000
  }'
```

### `GET /health`

```bash
curl "http://127.0.0.1:8000/health"
```

### `GET /metrics`

```bash
curl "http://127.0.0.1:8000/metrics"
```

## React Frontend

The original static demo remains available at `/demo`. A React/Vite demo is also available in `frontend-react/`.

Run the backend first:

```bash
uvicorn app.main:app --reload
```

Then run the React frontend:

```bash
cd frontend-react
npm install
npm run dev
```

Open `http://127.0.0.1:5173`.

The React demo includes debounced suggestions, keyboard navigation, suggestion click logging through `/search`, trending suggestions when the input is empty, latency display, and cache source display (`cache` or `trie`).

## Trie Design

The Trie is stored in memory for low-latency prefix lookup. Each node stores:

- `children`: next-character map
- `is_end_of_word`: whether a full suggestion ends at this node
- `top_suggestions`: pre-ranked best suggestions for the prefix represented by the node

Insert walks each character in the normalized phrase and updates `top_suggestions` at every node. The list is kept sorted by score descending, then alphabetically, and capped at `TRIE_TOP_K`.

Search walks the normalized prefix in `O(m)`, where `m` is prefix length, and returns the node's precomputed top suggestions.

## Ranking Formula

Scores are recalculated during seed, admin updates, and batch updates:

```text
final_score =
    0.40 * search_frequency_score
  + 0.25 * click_score
  + 0.20 * recency_score
  + 0.10 * conversion_score
  + 0.05 * business_boost
```

Counts are normalized against the max active count in the database. Recency decays linearly over 30 days. The final score is clamped to `[0, 1]` and rounded to 4 decimals.

## Caching

The cache service uses an interface-style abstraction:

- `get(key)`
- `set(key, value, ttl_seconds)`
- `delete(key)`
- `clear()`

Cache keys:

- `suggest:{normalized_query}:{limit}:fuzzy={0|1}`
- `trending:{normalized_prefix}:{limit}`

Suggestion cache TTL defaults to 300 seconds. Trending cache TTL defaults to 60 seconds.

By default, `CACHE_BACKEND=memory` uses the in-process TTL cache. Set `CACHE_BACKEND=redis` and `REDIS_URL=redis://...` to use Redis. Redis cache clearing only deletes keys in the app namespace rather than flushing the entire Redis database.

## Fuzzy Suggestions

`/suggest` is strict prefix search by default. When `fuzzy=true`, the service first tries the normal Trie lookup. If no prefix results are found, it scans indexed suggestions with a bounded edit-distance fallback.

Examples:

- `githb` can return `github`
- `iphnoe` can return `iphone`

This is intentionally simple for local/demo use. A production system would use a BK-tree, SymSpell-style dictionary, search engine, or precomputed typo index rather than scanning all suggestions.

## Trending Suggestions

`/trending` first aggregates search logs from the last 24 hours. For a prefix, only normalized queries starting with that prefix are considered. Scores are calculated as:

```text
trend_score = query_count / max_query_count
```

If no recent logs match, the endpoint falls back to seeded rows in `trending_suggestions`.

## Batch Updates

Run:

```bash
python scripts/batch_update_suggestions.py
```

The batch job:

1. Reads search logs.
2. Aggregates query and selected-suggestion counts.
3. Updates matching suggestions.
4. Creates new suggestions for frequent queries.
5. Recalculates scores.
6. Refreshes trending rows.
7. Rebuilds the Trie.

## ORCAS Import Script

Run:

```bash
python scripts/import_orcas.py --input data/orcas.tsv.gz --max-rows 100000 --min-count 2 --top-n 50000
```

Useful options:

- `--input`: gzipped TSV path, default `data/orcas.tsv.gz`
- `--max-rows`: cap rows read for local development
- `--min-count`: only import queries seen at least this many times
- `--top-n`: import the top N queries by frequency
- `--track-unique-docs`: calculate `click_count` from unique document IDs
- `--batch-size`: number of suggestions written per database batch

Example output:

```text
ORCAS import complete.
Input file: data/orcas.tsv.gz
Rows processed: 100000
Malformed rows skipped: 12
Unique queries found: 22000
Suggestions imported: 5000
Min count: 2
Top N: 50000
Trie rebuilt successfully.
```

## Benchmarking

Run the backend and seed/import data, then benchmark `/suggest`:

```bash
python scripts/benchmark.py \
  --base-url http://127.0.0.1:8000 \
  --requests 1000 \
  --concurrency 25 \
  --queries iph,git,mac,lap,hea
```

The benchmark prints average, p50, p95, and p99 latency plus cache hit ratio when `/metrics` is reachable.

## Error Handling

- Empty `q` returns an empty suggestion list.
- Missing `q` returns `400`.
- Invalid low limit returns `400`.
- Limits above `20` are capped to `20`.
- Unauthorized admin calls return `401`.
- Malformed JSON or schema violations return FastAPI `422`.
- Cache failures are logged and fall back to Trie/database lookup.

## Security

Public read and search APIs are unauthenticated for the local demo. Admin APIs require:

```text
X-Admin-Token: dev-admin-token
```

The token is configured through `ADMIN_TOKEN`. SQL access uses SQLAlchemy ORM parameters rather than string interpolation. Request logging middleware includes a clear placeholder for production rate limiting, typically backed by Redis counters.

## Observability

The app logs:

- Request method and path
- Cache hit/miss
- Trie lookup time
- Suggestion count returned
- Search event recording
- Admin updates
- Trie rebuilds
- Batch job summaries

`/metrics` exposes simple in-process counters for local inspection.

## Scalability Discussion

This local implementation uses SQLite and an in-memory cache for simplicity. A production version would typically use:

- PostgreSQL or DynamoDB for durable storage
- Redis for distributed caching
- Kafka for search, click, and conversion event streaming
- Spark or Flink for batch and stream processing
- Multiple Suggestion Service replicas behind a load balancer
- Sharded Trie indexes by prefix range
- Blue-green index deployment for safe Trie refreshes
- Prometheus and Grafana for metrics, dashboards, and alerts

The system is intentionally eventually consistent. Typeahead suggestions do not require strong consistency; it is acceptable for newly trending queries or admin updates to appear after cache expiration, index refresh, or deployment.

For very large ORCAS imports, use Spark, Flink, or a database aggregation job instead of Python dictionaries. The local ORCAS importer is intended for assignment-scale and demo-scale imports where `--max-rows`, `--min-count`, and `--top-n` keep memory use practical.

## Trade-offs

- In-memory Trie is fast and simple, but every service replica owns its own copy.
- Full Trie rebuild after admin update is acceptable for the demo, but large catalogs need incremental updates or blue-green index swaps.
- SQLite is easy to run locally, but PostgreSQL is a better fit for concurrent production writes.
- The cache is process-local, so cache hit rate does not carry across replicas.
- Trending is computed on demand from recent logs for the demo; production should precompute hot prefixes.

## Future Improvements

- Add a managed Redis deployment and cache-key observability dashboards.
- Add async database access if endpoint concurrency becomes database-bound.
- Add admin authentication through OAuth/JWT instead of a static token.
- Store click and conversion events separately from search logs.
- Add prefix-sharded Trie snapshots and atomic index swapping.
- Add Prometheus metrics and structured JSON logging.
- Add a production-grade typo index for fuzzy suggestions.
