import argparse
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR))

from app.database import SessionLocal, init_db  # noqa: E402
from app.services.orcas_loader import (  # noqa: E402
    OrcasImportConfig,
    import_orcas_dataset,
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Import ORCAS query-click data into the suggestion index."
    )
    parser.add_argument(
        "--input",
        type=Path,
        default=Path("data/orcas.tsv.gz"),
        help="Path to ORCAS gzipped TSV file. Default: data/orcas.tsv.gz",
    )
    parser.add_argument(
        "--max-rows",
        type=int,
        default=None,
        help="Maximum number of ORCAS data rows to read.",
    )
    parser.add_argument(
        "--min-count",
        type=int,
        default=1,
        help="Minimum query frequency required for import.",
    )
    parser.add_argument(
        "--top-n",
        type=int,
        default=None,
        help="Maximum number of suggestions to import after ranking by frequency.",
    )
    parser.add_argument(
        "--track-unique-docs",
        action="store_true",
        help="Count unique clicked document IDs per query for click_count.",
    )
    parser.add_argument(
        "--batch-size",
        type=int,
        default=1000,
        help="Number of suggestions to write per database batch.",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    config = OrcasImportConfig(
        input_path=args.input,
        max_rows=args.max_rows,
        min_count=args.min_count,
        top_n=args.top_n,
        track_unique_docs=args.track_unique_docs,
        batch_size=args.batch_size,
    )

    try:
        init_db()
        with SessionLocal() as db:
            summary = import_orcas_dataset(db, config)
    except (FileNotFoundError, ValueError, OSError) as exc:
        print(f"ORCAS import failed: {exc}", file=sys.stderr)
        return 1

    print("ORCAS import complete.")
    print(f"Input file: {summary.input_file}")
    print(f"Rows processed: {summary.rows_processed}")
    print(f"Malformed rows skipped: {summary.malformed_rows}")
    print(f"Unique queries found: {summary.unique_queries}")
    print(f"Suggestions imported: {summary.suggestions_imported}")
    print(f"Min count: {summary.min_count}")
    print(f"Top N: {summary.top_n}")
    print("Trie rebuilt successfully." if summary.trie_rebuilt else "Trie rebuild skipped.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
