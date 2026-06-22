import logging
import time
from datetime import datetime, timezone
from typing import Any, Iterable

from sqlalchemy.orm import Session

from app.config import settings
from app.models import SearchLog, Suggestion
from app.services.cache_service import cache
from app.services.metrics_service import metrics
from app.services.ranking_service import calculate_score
from app.services.trie import prefix_index
from app.utils.text import normalize_text

logger = logging.getLogger(__name__)


def _read_value(item: Any, name: str, default: Any = None) -> Any:
    if isinstance(item, dict):
        return item.get(name, default)
    return getattr(item, name, default)


def suggestion_cache_key(normalized_query: str, limit: int, fuzzy: bool = False) -> str:
    return f"suggest:{normalized_query}:{limit}:fuzzy={int(fuzzy)}"


def get_suggestions(query: str, limit: int = 5, fuzzy: bool = False) -> dict[str, Any]:
    normalized_query = normalize_text(query)
    metrics.increment("suggest_requests")

    if not normalized_query:
        return {"query": normalized_query, "suggestions": [], "source": "trie"}

    key = suggestion_cache_key(normalized_query, limit, fuzzy=fuzzy)
    try:
        cached = cache.get(key)
    except Exception:
        logger.exception("Cache lookup failed; falling back to Trie")
        cached = None

    if cached is not None:
        metrics.increment("cache_hits")
        logger.info("Cache hit for prefix=%s limit=%s", normalized_query, limit)
        return {"query": normalized_query, "suggestions": cached, "source": "cache"}

    metrics.increment("cache_misses")
    start = time.perf_counter()
    raw_suggestions = prefix_index.search(normalized_query, limit)
    if not raw_suggestions and fuzzy:
        raw_suggestions = prefix_index.fuzzy_search(normalized_query, limit)
    lookup_ms = (time.perf_counter() - start) * 1000
    suggestions = [
        {"text": item["text"], "score": item["score"]} for item in raw_suggestions
    ]

    try:
        cache.set(key, suggestions, ttl_seconds=settings.suggestion_cache_ttl_seconds)
    except Exception:
        logger.exception("Cache write failed after Trie lookup")

    logger.info(
        "Trie lookup prefix=%s limit=%s returned=%s lookup_ms=%.3f",
        normalized_query,
        limit,
        len(suggestions),
        lookup_ms,
    )
    return {"query": normalized_query, "suggestions": suggestions, "source": "trie"}


def record_search_event(
    db: Session,
    user_id: str,
    query: str,
    selected_suggestion: str | None = None,
) -> None:
    normalized_query = normalize_text(query)
    if not normalized_query:
        raise ValueError("query must not be empty")

    selected = selected_suggestion.strip() if selected_suggestion else None
    db.add(
        SearchLog(
            user_id=user_id.strip(),
            query=query.strip(),
            normalized_query=normalized_query,
            selected_suggestion=selected,
        )
    )
    db.commit()
    metrics.increment("search_events")
    logger.info("Search event recorded user_id=%s query=%s", user_id, normalized_query)


def recalculate_all_scores(db: Session) -> None:
    active_suggestions = (
        db.query(Suggestion).filter(Suggestion.is_active.is_(True)).all()
    )
    max_search_count = max((item.search_count for item in active_suggestions), default=0)
    max_click_count = max((item.click_count for item in active_suggestions), default=0)
    max_conversion_count = max(
        (item.conversion_count for item in active_suggestions), default=0
    )

    for suggestion in active_suggestions:
        suggestion.score = calculate_score(
            suggestion,
            max_search_count=max_search_count,
            max_click_count=max_click_count,
            max_conversion_count=max_conversion_count,
        )


def rebuild_trie_from_db(db: Session) -> int:
    active_suggestions = (
        db.query(Suggestion)
        .filter(Suggestion.is_active.is_(True))
        .order_by(Suggestion.score.desc(), Suggestion.normalized_phrase.asc())
        .all()
    )
    count = prefix_index.rebuild(active_suggestions)
    cache.clear()
    metrics.increment("trie_rebuilds")
    logger.info("Trie index rebuilt suggestion_count=%s", count)
    return count


def upsert_suggestions(db: Session, suggestions: Iterable[Any]) -> int:
    now = datetime.now(timezone.utc)
    updated_count = 0

    for item in suggestions:
        text = str(_read_value(item, "text", "")).strip()
        normalized = normalize_text(text)
        if not normalized:
            raise ValueError("suggestion text must not be empty")

        category_raw = _read_value(item, "category")
        category = normalize_text(category_raw) if category_raw else None

        existing = (
            db.query(Suggestion)
            .filter(Suggestion.normalized_phrase == normalized)
            .one_or_none()
        )
        if existing is None:
            db.add(
                Suggestion(
                    phrase=text,
                    normalized_phrase=normalized,
                    category=category,
                    search_count=int(_read_value(item, "search_count", 0)),
                    click_count=int(_read_value(item, "click_count", 0)),
                    conversion_count=int(_read_value(item, "conversion_count", 0)),
                    business_boost=float(_read_value(item, "business_boost", 0.0)),
                    score=0.0,
                    is_active=True,
                    created_at=now,
                    updated_at=now,
                )
            )
        else:
            existing.phrase = text
            existing.normalized_phrase = normalized
            existing.category = category
            existing.search_count = int(_read_value(item, "search_count", 0))
            existing.click_count = int(_read_value(item, "click_count", 0))
            existing.conversion_count = int(_read_value(item, "conversion_count", 0))
            existing.business_boost = float(_read_value(item, "business_boost", 0.0))
            existing.is_active = True
            existing.updated_at = now

        updated_count += 1

    db.flush()
    recalculate_all_scores(db)
    db.commit()
    rebuild_trie_from_db(db)
    metrics.increment("admin_updates")
    logger.info("Suggestion upsert completed updated_count=%s", updated_count)
    return updated_count
