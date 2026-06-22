from datetime import datetime, timezone
from typing import Any

from app.utils.text import clamp


def normalize_count(value: int | float, max_value: int | float) -> float:
    if max_value <= 0:
        return 0.0
    return clamp(float(value) / float(max_value))


def calculate_recency_score(updated_at: Any) -> float:
    if updated_at is None:
        return 0.0

    if isinstance(updated_at, str):
        try:
            updated_at = datetime.fromisoformat(updated_at)
        except ValueError:
            return 0.0

    if updated_at.tzinfo is None:
        updated_at = updated_at.replace(tzinfo=timezone.utc)

    age_days = max(0.0, (datetime.now(timezone.utc) - updated_at).total_seconds() / 86400)
    # Fresh updates score near 1.0 and linearly decay to 0 over 30 days.
    return clamp(1.0 - (age_days / 30.0))


def calculate_score(
    suggestion: Any,
    max_search_count: int,
    max_click_count: int,
    max_conversion_count: int,
) -> float:
    search_frequency_score = normalize_count(suggestion.search_count, max_search_count)
    click_score = normalize_count(suggestion.click_count, max_click_count)
    conversion_score = normalize_count(
        suggestion.conversion_count, max_conversion_count
    )
    recency_score = calculate_recency_score(getattr(suggestion, "updated_at", None))
    business_boost = clamp(float(getattr(suggestion, "business_boost", 0.0)))

    final_score = (
        0.40 * search_frequency_score
        + 0.25 * click_score
        + 0.20 * recency_score
        + 0.10 * conversion_score
        + 0.05 * business_boost
    )
    return round(clamp(final_score), 4)


def sort_suggestion_payloads(payloads: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return sorted(payloads, key=lambda item: (-float(item["score"]), item["text"]))
