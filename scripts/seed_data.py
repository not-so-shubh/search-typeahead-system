import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR))

from app.database import SessionLocal, init_db  # noqa: E402
from app.models import SearchLog, Suggestion, TrendingSuggestion  # noqa: E402
from app.services.suggestion_service import upsert_suggestions  # noqa: E402
from app.utils.text import normalize_text  # noqa: E402


DATA_FILE = ROOT_DIR / "data" / "sample_suggestions.json"


def load_sample_suggestions() -> list[dict]:
    with DATA_FILE.open("r", encoding="utf-8") as file:
        return json.load(file)


def seed_trending_suggestions() -> int:
    now = datetime.now(timezone.utc)
    window_start = now - timedelta(hours=24)
    entries = [
        ("", "iphone 16", 0.98),
        ("", "iphone", 0.96),
        ("", "macbook air", 0.92),
        ("", "wireless headphones", 0.89),
        ("", "gaming laptop", 0.86),
        ("iph", "iphone 16", 0.96),
        ("iph", "iphone 15 pro", 0.93),
        ("iph", "iphone case", 0.88),
        ("ipa", "ipad", 0.91),
        ("ipa", "ipad case", 0.82),
        ("mac", "macbook air", 0.95),
        ("mac", "macbook pro", 0.91),
        ("lap", "laptop", 0.93),
        ("lap", "laptop bag", 0.83),
        ("gam", "gaming laptop", 0.90),
        ("gam", "gaming mouse", 0.86),
        ("hea", "headphones", 0.91),
        ("hea", "wireless headphones", 0.88),
    ]

    with SessionLocal() as db:
        db.query(TrendingSuggestion).delete()
        for prefix, phrase, score in entries:
            db.add(
                TrendingSuggestion(
                    prefix=normalize_text(prefix),
                    phrase=normalize_text(phrase),
                    trend_score=score,
                    window_start=window_start,
                    window_end=now,
                )
            )
        db.commit()
    return len(entries)


def main() -> None:
    init_db()
    suggestions = load_sample_suggestions()
    with SessionLocal() as db:
        db.query(SearchLog).delete()
        db.query(Suggestion).delete()
        db.commit()
        updated_count = upsert_suggestions(db, suggestions)
    trending_count = seed_trending_suggestions()
    print("Seed data loaded successfully.")
    print(f"Suggestions upserted: {updated_count}")
    print(f"Trending suggestions seeded: {trending_count}")


if __name__ == "__main__":
    main()
