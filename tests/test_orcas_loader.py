import gzip
from collections.abc import Generator
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.database import Base
from app.models import Suggestion
from app.services.cache_service import cache
from app.services.orcas_loader import OrcasImportConfig, import_orcas_dataset
from app.services.suggestion_service import get_suggestions
from app.services.trie import prefix_index


@pytest.fixture()
def db_session(tmp_path) -> Generator[Session, None, None]:
    engine = create_engine(
        f"sqlite:///{tmp_path / 'orcas.db'}",
        connect_args={"check_same_thread": False},
        future=True,
    )
    TestingSessionLocal = sessionmaker(
        bind=engine, autocommit=False, autoflush=False, future=True
    )
    Base.metadata.create_all(bind=engine)

    prefix_index.clear()
    cache.clear()
    with TestingSessionLocal() as db:
        yield db
    prefix_index.clear()
    cache.clear()


def _write_orcas_file(path: Path, rows: list[str]) -> Path:
    with gzip.open(path, mode="wt", encoding="utf-8") as file:
        if rows:
            file.write("\n".join(rows))
            file.write("\n")
    return path


def _suggestion(db: Session, phrase: str) -> Suggestion:
    suggestion = (
        db.query(Suggestion)
        .filter(Suggestion.normalized_phrase == phrase)
        .one_or_none()
    )
    assert suggestion is not None
    return suggestion


def test_imports_file_with_header(db_session: Session, tmp_path: Path) -> None:
    input_file = _write_orcas_file(
        tmp_path / "orcas-header.tsv.gz",
        [
            "query_id\tquery_text\tdocument_id\turl",
            "1\tgithub\tD1\thttps://github.com",
            "1\tgithub\tD2\thttps://desktop.github.com",
            "2\tgmail\tD3\thttps://mail.google.com",
            "3\tgitlab\tD4\thttps://gitlab.com",
            "4\tgithub\tD2\thttps://github.com",
        ],
    )

    summary = import_orcas_dataset(
        db_session,
        OrcasImportConfig(input_path=input_file, track_unique_docs=True),
    )

    assert summary.rows_processed == 5
    assert summary.malformed_rows == 0
    assert summary.unique_queries == 3
    assert summary.suggestions_imported == 3
    github = _suggestion(db_session, "github")
    assert github.search_count == 3
    assert github.click_count == 2
    assert github.category == "orcas"


def test_imports_file_without_header(db_session: Session, tmp_path: Path) -> None:
    input_file = _write_orcas_file(
        tmp_path / "orcas-no-header.tsv.gz",
        [
            "1\tgithub\tD1\thttps://github.com",
            "2\tgmail\tD2\thttps://mail.google.com",
        ],
    )

    summary = import_orcas_dataset(db_session, OrcasImportConfig(input_path=input_file))

    assert summary.rows_processed == 2
    assert summary.unique_queries == 2
    assert _suggestion(db_session, "github").search_count == 1
    assert _suggestion(db_session, "gmail").click_count == 1


def test_skips_malformed_rows(db_session: Session, tmp_path: Path) -> None:
    input_file = _write_orcas_file(
        tmp_path / "orcas-malformed.tsv.gz",
        [
            "query_id\tquery_text\tdocument_id\turl",
            "1\tgithub\tD1\thttps://github.com",
            "bad-row",
            "2\tgitlab\tD2\thttps://gitlab.com",
        ],
    )

    summary = import_orcas_dataset(db_session, OrcasImportConfig(input_path=input_file))

    assert summary.rows_processed == 3
    assert summary.malformed_rows == 1
    assert summary.suggestions_imported == 2


def test_applies_min_count(db_session: Session, tmp_path: Path) -> None:
    input_file = _write_orcas_file(
        tmp_path / "orcas-min-count.tsv.gz",
        [
            "1\tgithub\tD1\thttps://github.com",
            "2\tgithub\tD2\thttps://desktop.github.com",
            "3\tgmail\tD3\thttps://mail.google.com",
        ],
    )

    summary = import_orcas_dataset(
        db_session,
        OrcasImportConfig(input_path=input_file, min_count=2),
    )

    assert summary.suggestions_imported == 1
    assert _suggestion(db_session, "github").search_count == 2
    assert (
        db_session.query(Suggestion)
        .filter(Suggestion.normalized_phrase == "gmail")
        .one_or_none()
        is None
    )


def test_applies_top_n(db_session: Session, tmp_path: Path) -> None:
    input_file = _write_orcas_file(
        tmp_path / "orcas-top-n.tsv.gz",
        [
            "1\tgithub\tD1\thttps://github.com",
            "2\tgithub\tD2\thttps://desktop.github.com",
            "3\tgithub\tD3\thttps://github.com",
            "4\tgmail\tD4\thttps://mail.google.com",
            "5\tgmail\tD5\thttps://mail.google.com",
            "6\tgitlab\tD6\thttps://gitlab.com",
        ],
    )

    summary = import_orcas_dataset(
        db_session,
        OrcasImportConfig(input_path=input_file, top_n=2),
    )

    imported = {
        row.normalized_phrase
        for row in db_session.query(Suggestion).order_by(Suggestion.normalized_phrase)
    }
    assert summary.suggestions_imported == 2
    assert imported == {"github", "gmail"}


def test_rebuilds_trie_so_suggest_returns_github(
    db_session: Session, tmp_path: Path
) -> None:
    input_file = _write_orcas_file(
        tmp_path / "orcas-trie.tsv.gz",
        [
            "1\tgithub\tD1\thttps://github.com",
            "2\tgithub\tD2\thttps://desktop.github.com",
            "3\tgithub\tD3\thttps://github.com",
            "4\tgitlab\tD4\thttps://gitlab.com",
        ],
    )

    summary = import_orcas_dataset(db_session, OrcasImportConfig(input_path=input_file))
    response = get_suggestions("git", limit=5)

    assert summary.trie_rebuilt is True
    assert response["suggestions"][0]["text"] == "github"


def test_track_unique_docs_calculates_unique_document_count(
    db_session: Session, tmp_path: Path
) -> None:
    input_file = _write_orcas_file(
        tmp_path / "orcas-unique-docs.tsv.gz",
        [
            "1\tgithub\tD1\thttps://github.com",
            "2\tgithub\tD2\thttps://desktop.github.com",
            "3\tgithub\tD2\thttps://github.com",
        ],
    )

    import_orcas_dataset(
        db_session,
        OrcasImportConfig(input_path=input_file, track_unique_docs=True),
    )

    github = _suggestion(db_session, "github")
    assert github.search_count == 3
    assert github.click_count == 2


def test_empty_or_missing_file_raises_clear_error(
    db_session: Session, tmp_path: Path
) -> None:
    missing_file = tmp_path / "missing.tsv.gz"
    with pytest.raises(FileNotFoundError, match="ORCAS input file not found"):
        import_orcas_dataset(db_session, OrcasImportConfig(input_path=missing_file))

    empty_file = _write_orcas_file(tmp_path / "empty.tsv.gz", [])
    with pytest.raises(ValueError, match="empty or contains no data rows"):
        import_orcas_dataset(db_session, OrcasImportConfig(input_path=empty_file))
