import logging
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import desc, func
from sqlalchemy.orm import Session

from app.config import settings
from app.models import SearchLog, TrendingSuggestion
from app.services.cache_service import cache
from app.services.metrics_service import metrics
from app.utils.text import normalize_text

logger = logging.getLogger(__name__)


def trending_cache_key(normalized_prefix: str, limit: int) -> str:
    return f"trending:{normalized_prefix}:{limit}"


def get_trending_suggestions(
    db: Session, prefix: str | None = None, limit: int = 5
) -> dict[str, Any]:
    normalized_prefix = normalize_text(prefix)
    metrics.increment("trending_requests")
    key = trending_cache_key(normalized_prefix, limit)

    try:
        cached = cache.get(key)
    except Exception:
        logger.exception("Trending cache lookup failed; falling back to database")
        cached = None

    if cached is not None:
        metrics.increment("cache_hits")
        logger.info("Trending cache hit prefix=%s limit=%s", normalized_prefix, limit)
        return {"prefix": normalized_prefix, "suggestions": cached}

    metrics.increment("cache_misses")
    suggestions = _from_recent_search_logs(db, normalized_prefix, limit)
    if not suggestions:
        suggestions = _from_seeded_trending(db, normalized_prefix, limit)

    try:
        cache.set(key, suggestions, ttl_seconds=settings.trending_cache_ttl_seconds)
    except Exception:
        logger.exception("Trending cache write failed")

    logger.info(
        "Trending lookup prefix=%s limit=%s returned=%s",
        normalized_prefix,
        limit,
        len(suggestions),
    )
    return {"prefix": normalized_prefix, "suggestions": suggestions}


def _from_recent_search_logs(
    db: Session, normalized_prefix: str, limit: int
) -> list[dict[str, Any]]:
    cutoff = datetime.now(timezone.utc) - timedelta(hours=24)
    query = (
        db.query(
            SearchLog.normalized_query,
            func.count(SearchLog.id).label("query_count"),
        )
        .filter(SearchLog.created_at >= cutoff)
        .group_by(SearchLog.normalized_query)
    )
    if normalized_prefix:
        query = query.filter(SearchLog.normalized_query.like(f"{normalized_prefix}%"))

    rows = (
        query.order_by(desc("query_count"), SearchLog.normalized_query.asc())
        .limit(limit)
        .all()
    )
    if not rows:
        return []

    max_count = max((row.query_count for row in rows), default=0)
    if max_count <= 0:
        return []

    return [
        {
            "text": row.normalized_query,
            "trend_score": round(float(row.query_count) / float(max_count), 4),
        }
        for row in rows
    ]


def _from_seeded_trending(
    db: Session, normalized_prefix: str, limit: int
) -> list[dict[str, Any]]:
    query = db.query(TrendingSuggestion)
    if normalized_prefix:
        query = query.filter(TrendingSuggestion.prefix == normalized_prefix)
    rows = (
        query.order_by(TrendingSuggestion.trend_score.desc(), TrendingSuggestion.phrase.asc())
        .limit(limit)
        .all()
    )

    if normalized_prefix and not rows:
        rows = (
            db.query(TrendingSuggestion)
            .filter(TrendingSuggestion.phrase.ilike(f"{normalized_prefix}%"))
            .order_by(TrendingSuggestion.trend_score.desc(), TrendingSuggestion.phrase.asc())
            .limit(limit)
            .all()
        )

    deduped: dict[str, float] = {}
    for row in rows:
        deduped[row.phrase] = max(deduped.get(row.phrase, 0.0), row.trend_score)

    return [
        {"text": phrase, "trend_score": round(score, 4)}
        for phrase, score in sorted(
            deduped.items(), key=lambda item: (-item[1], item[0])
        )[:limit]
    ]
