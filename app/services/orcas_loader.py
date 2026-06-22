import gzip
import logging
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy.orm import Session

from app.models import Suggestion
from app.services.suggestion_service import recalculate_all_scores, rebuild_trie_from_db
from app.utils.text import normalize_text

logger = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).resolve().parents[2]
MAX_QUERY_LENGTH = 120


@dataclass(frozen=True)
class OrcasImportConfig:
    input_path: Path
    max_rows: int | None = None
    min_count: int = 1
    top_n: int | None = None
    track_unique_docs: bool = False
    batch_size: int = 1000


@dataclass(frozen=True)
class OrcasImportSummary:
    input_file: str
    rows_processed: int
    malformed_rows: int
    unique_queries: int
    suggestions_imported: int
    min_count: int
    top_n: int | None
    trie_rebuilt: bool


@dataclass(frozen=True)
class _OrcasRow:
    query_text: str
    document_id: str


def import_orcas_dataset(
    db: Session, config: OrcasImportConfig
) -> OrcasImportSummary:
    input_path = _resolve_input_path(config.input_path)
    _validate_config(config)

    if not input_path.exists():
        raise FileNotFoundError(f"ORCAS input file not found: {input_path}")
    if not input_path.is_file():
        raise ValueError(f"ORCAS input path is not a file: {input_path}")

    query_counts: dict[str, int] = defaultdict(int)
    query_originals: dict[str, str] = {}
    query_first_seen: dict[str, int] = {}
    query_documents: dict[str, set[str]] = defaultdict(set)
    rows_processed = 0
    malformed_rows = 0
    saw_any_row = False

    with gzip.open(input_path, mode="rt", encoding="utf-8", errors="replace") as file:
        for line_number, line in enumerate(file, start=1):
            row = _parse_orcas_line(line)

            if line_number == 1 and row == "header":
                saw_any_row = True
                continue

            if config.max_rows is not None and rows_processed >= config.max_rows:
                break

            rows_processed += 1
            saw_any_row = True

            if row is None or row == "header":
                malformed_rows += 1
                continue

            normalized_query = normalize_text(row.query_text)
            if (
                not normalized_query
                or len(normalized_query) < 2
                or len(normalized_query) > MAX_QUERY_LENGTH
            ):
                continue

            query_counts[normalized_query] += 1
            query_first_seen.setdefault(normalized_query, len(query_first_seen))
            query_originals.setdefault(
                normalized_query, _display_query(row.query_text, normalized_query)
            )
            if config.track_unique_docs and row.document_id:
                query_documents[normalized_query].add(row.document_id)

    if not saw_any_row or rows_processed == 0:
        raise ValueError(f"ORCAS input file is empty or contains no data rows: {input_path}")

    selected_queries = _select_queries(
        query_counts=query_counts,
        query_first_seen=query_first_seen,
        min_count=config.min_count,
        top_n=config.top_n,
    )

    imported_count = _upsert_orcas_suggestions(
        db=db,
        selected_queries=selected_queries,
        query_originals=query_originals,
        query_documents=query_documents,
        track_unique_docs=config.track_unique_docs,
        batch_size=config.batch_size,
    )

    recalculate_all_scores(db)
    db.commit()
    rebuild_trie_from_db(db)

    logger.info(
        "ORCAS import complete input=%s rows=%s malformed=%s unique_queries=%s "
        "imported=%s min_count=%s top_n=%s track_unique_docs=%s",
        input_path,
        rows_processed,
        malformed_rows,
        len(query_counts),
        imported_count,
        config.min_count,
        config.top_n,
        config.track_unique_docs,
    )

    return OrcasImportSummary(
        input_file=str(config.input_path),
        rows_processed=rows_processed,
        malformed_rows=malformed_rows,
        unique_queries=len(query_counts),
        suggestions_imported=imported_count,
        min_count=config.min_count,
        top_n=config.top_n,
        trie_rebuilt=True,
    )


def _resolve_input_path(input_path: Path) -> Path:
    if input_path.is_absolute():
        return input_path
    return PROJECT_ROOT / input_path


def _validate_config(config: OrcasImportConfig) -> None:
    if config.max_rows is not None and config.max_rows < 1:
        raise ValueError("max_rows must be at least 1 when provided")
    if config.min_count < 1:
        raise ValueError("min_count must be at least 1")
    if config.top_n is not None and config.top_n < 1:
        raise ValueError("top_n must be at least 1 when provided")
    if config.batch_size < 1:
        raise ValueError("batch_size must be at least 1")


def _parse_orcas_line(line: str) -> _OrcasRow | str | None:
    stripped = line.rstrip("\r\n")
    if not stripped:
        return None

    fields = stripped.split("\t", 3)
    if len(fields) != 4:
        return None

    if _is_header(fields):
        return "header"

    _, query_text, document_id, _ = fields
    return _OrcasRow(query_text=query_text, document_id=document_id.strip())


def _is_header(fields: list[str]) -> bool:
    lowered = [field.strip().lower() for field in fields]
    return lowered[:4] == ["query_id", "query_text", "document_id", "url"]


def _display_query(query_text: str, fallback: str) -> str:
    display = " ".join(query_text.strip().split())
    return display or fallback


def _select_queries(
    query_counts: dict[str, int],
    query_first_seen: dict[str, int],
    min_count: int,
    top_n: int | None,
) -> list[tuple[str, int]]:
    filtered = [
        (normalized_query, count)
        for normalized_query, count in query_counts.items()
        if count >= min_count
    ]
    filtered.sort(
        key=lambda item: (
            -item[1],
            query_first_seen.get(item[0], len(query_first_seen)),
            item[0],
        )
    )
    if top_n is None:
        return filtered
    return filtered[:top_n]


def _upsert_orcas_suggestions(
    db: Session,
    selected_queries: list[tuple[str, int]],
    query_originals: dict[str, str],
    query_documents: dict[str, set[str]],
    track_unique_docs: bool,
    batch_size: int,
) -> int:
    imported_count = 0
    now = datetime.now(timezone.utc)

    for batch in _chunks(selected_queries, batch_size):
        normalized_phrases = [normalized_query for normalized_query, _ in batch]
        existing_suggestions = (
            db.query(Suggestion)
            .filter(Suggestion.normalized_phrase.in_(normalized_phrases))
            .all()
        )
        existing_by_phrase = {
            suggestion.normalized_phrase: suggestion
            for suggestion in existing_suggestions
        }

        for normalized_query, search_count in batch:
            click_count = (
                len(query_documents.get(normalized_query, set()))
                if track_unique_docs
                else search_count
            )
            phrase = query_originals.get(normalized_query, normalized_query)
            existing = existing_by_phrase.get(normalized_query)

            if existing is None:
                db.add(
                    Suggestion(
                        phrase=phrase,
                        normalized_phrase=normalized_query,
                        category="orcas",
                        search_count=search_count,
                        click_count=click_count,
                        conversion_count=0,
                        business_boost=0.0,
                        score=0.0,
                        is_active=True,
                        created_at=now,
                        updated_at=now,
                    )
                )
            else:
                existing.phrase = phrase
                existing.category = "orcas"
                existing.search_count = search_count
                existing.click_count = click_count
                existing.conversion_count = 0
                existing.business_boost = 0.0
                existing.is_active = True
                existing.updated_at = now

            imported_count += 1

        db.flush()
        db.commit()

    return imported_count


def _chunks(
    values: list[tuple[str, int]], batch_size: int
) -> Iterable[list[tuple[str, int]]]:
    for start in range(0, len(values), batch_size):
        yield values[start : start + batch_size]
