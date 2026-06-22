# Dataset Source

This project supports two dataset sources.

1. ORCAS query-click dataset
   - File: `data/orcas.tsv.gz`
   - Format: gzipped TSV
   - Fields: `query_id`, `query_text`, `document_id`, `url`
   - Usage: `query_text` is used as the typeahead phrase; query frequency and clicked documents are used to derive `search_count` and `click_count`.

2. Synthetic demo seed data
   - File: `data/sample_suggestions.json`
   - Usage: small local dataset for quick setup, tests, and demos.

The ORCAS dataset is not committed to git because it can be large. Place it under `data/orcas.tsv.gz` and run `scripts/import_orcas.py`. Docker Compose mounts the local `data/` directory into the backend container at `/app/data`.
