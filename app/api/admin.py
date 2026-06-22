from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.dependencies import get_db, require_admin_token
from app.schemas import (
    AdminUpdateRequest,
    AdminUpdateResponse,
    OrcasImportRequest,
    OrcasImportResponse,
    RebuildIndexResponse,
)
from app.services.orcas_loader import OrcasImportConfig, import_orcas_dataset
from app.services.suggestion_service import rebuild_trie_from_db, upsert_suggestions

router = APIRouter(
    prefix="/admin",
    tags=["admin"],
    dependencies=[Depends(require_admin_token)],
)


@router.post("/update-suggestions", response_model=AdminUpdateResponse)
def update_suggestions(
    payload: AdminUpdateRequest, db: Session = Depends(get_db)
) -> dict[str, int | str]:
    try:
        updated_count = upsert_suggestions(db, payload.suggestions)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    return {"status": "success", "updated_count": updated_count}


@router.post("/rebuild-index", response_model=RebuildIndexResponse)
def rebuild_index(db: Session = Depends(get_db)) -> dict[str, int | str]:
    suggestion_count = rebuild_trie_from_db(db)
    return {
        "status": "success",
        "message": "Trie index rebuilt",
        "suggestion_count": suggestion_count,
    }


@router.post("/import-orcas", response_model=OrcasImportResponse)
def import_orcas(
    payload: OrcasImportRequest, db: Session = Depends(get_db)
) -> dict[str, bool | int | str | None]:
    config = OrcasImportConfig(
        input_path=Path(payload.input_path),
        max_rows=payload.max_rows,
        min_count=payload.min_count,
        top_n=payload.top_n,
        track_unique_docs=payload.track_unique_docs,
        batch_size=payload.batch_size,
    )
    try:
        summary = import_orcas_dataset(db, config)
    except (FileNotFoundError, ValueError, OSError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    return {
        "status": "success",
        "input_file": summary.input_file,
        "rows_processed": summary.rows_processed,
        "malformed_rows": summary.malformed_rows,
        "unique_queries": summary.unique_queries,
        "suggestions_imported": summary.suggestions_imported,
        "min_count": summary.min_count,
        "top_n": summary.top_n,
        "trie_rebuilt": summary.trie_rebuilt,
    }
