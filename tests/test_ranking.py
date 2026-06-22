from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from app.services.ranking_service import calculate_score, sort_suggestion_payloads


def test_score_is_between_zero_and_one() -> None:
    suggestion = SimpleNamespace(
        search_count=100,
        click_count=50,
        conversion_count=10,
        business_boost=0.5,
        updated_at=datetime.now(timezone.utc),
    )

    score = calculate_score(suggestion, 100, 50, 10)

    assert 0.0 <= score <= 1.0


def test_higher_counts_produce_higher_score() -> None:
    now = datetime.now(timezone.utc)
    low = SimpleNamespace(
        search_count=10,
        click_count=5,
        conversion_count=1,
        business_boost=0.0,
        updated_at=now,
    )
    high = SimpleNamespace(
        search_count=100,
        click_count=50,
        conversion_count=10,
        business_boost=0.0,
        updated_at=now,
    )

    assert calculate_score(high, 100, 50, 10) > calculate_score(low, 100, 50, 10)


def test_recency_contributes_to_score() -> None:
    recent = SimpleNamespace(
        search_count=10,
        click_count=10,
        conversion_count=10,
        business_boost=0.0,
        updated_at=datetime.now(timezone.utc),
    )
    old = SimpleNamespace(
        search_count=10,
        click_count=10,
        conversion_count=10,
        business_boost=0.0,
        updated_at=datetime.now(timezone.utc) - timedelta(days=60),
    )

    assert calculate_score(recent, 10, 10, 10) > calculate_score(old, 10, 10, 10)


def test_tiebreaking_is_deterministic() -> None:
    payloads = [
        {"text": "iphone case", "score": 0.9},
        {"text": "iphone cable", "score": 0.9},
        {"text": "iphone", "score": 0.95},
    ]

    sorted_payloads = sort_suggestion_payloads(payloads)

    assert [item["text"] for item in sorted_payloads] == [
        "iphone",
        "iphone cable",
        "iphone case",
    ]
