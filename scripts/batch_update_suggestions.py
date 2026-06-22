import sys
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR))

from app.database import SessionLocal, init_db  # noqa: E402
from app.models import SearchLog, Suggestion, TrendingSuggestion  # noqa: E402
from app.services.suggestion_service import (  # noqa: E402
    rebuild_trie_from_db,
    recalculate_all_scores,
)
from app.utils.text import normalize_text  # noqa: E402


MIN_NEW_QUERY_COUNT = 2


def _refresh_trending_rows(query_counts: Counter[str]) -> int:
    now = datetime.now(timezone.utc)
    window_start = now - timedelta(hours=24)
    max_count = max(query_counts.values(), default=0)
    if max_count <= 0:
        return 0

    created = 0
    with SessionLocal() as db:
        db.query(TrendingSuggestion).delete()
        for phrase, count in query_counts.most_common(100):
            trend_score = round(float(count) / float(max_count), 4)
            prefixes = {"", phrase[:1], phrase[:2], phrase[:3]}
            for prefix in prefixes:
                db.add(
                    TrendingSuggestion(
                        prefix=normalize_text(prefix),
                        phrase=phrase,
                        trend_score=trend_score,
                        window_start=window_start,
                        window_end=now,
                    )
                )
                created += 1
        db.commit()
    return created


def main() -> None:
    init_db()
    now = datetime.now(timezone.utc)

    with SessionLocal() as db:
        logs = db.query(SearchLog).all()
        query_counts = Counter(
            log.normalized_query for log in logs if log.normalized_query
        )
        selected_counts = Counter(
            normalize_text(log.selected_suggestion)
            for log in logs
            if log.selected_suggestion
        )

        suggestions_updated = 0
        suggestions_created = 0
        for phrase, count in query_counts.items():
            suggestion = (
                db.query(Suggestion)
                .filter(Suggestion.normalized_phrase == phrase)
                .one_or_none()
            )
            if suggestion is None:
                if count < MIN_NEW_QUERY_COUNT:
                    continue
                db.add(
                    Suggestion(
                        phrase=phrase,
                        normalized_phrase=phrase,
                        category="user-generated",
                        search_count=count,
                        click_count=selected_counts.get(phrase, 0),
                        conversion_count=0,
                        business_boost=0.0,
                        score=0.0,
                        is_active=True,
                        created_at=now,
                        updated_at=now,
                    )
                )
                suggestions_created += 1
            else:
                suggestion.search_count += count
                suggestion.click_count += selected_counts.get(phrase, 0)
                suggestion.updated_at = now
                suggestions_updated += 1

        db.flush()
        recalculate_all_scores(db)
        db.commit()
        trie_count = rebuild_trie_from_db(db)

    trending_rows = _refresh_trending_rows(query_counts)

    print("Batch update complete.")
    print(f"Search logs processed: {len(logs)}")
    print(f"Suggestions updated: {suggestions_updated}")
    print(f"New suggestions created: {suggestions_created}")
    print(f"Trending rows refreshed: {trending_rows}")
    print(f"Trie rebuilt successfully. Suggestions indexed: {trie_count}")


if __name__ == "__main__":
    main()
