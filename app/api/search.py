from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.dependencies import get_db
from app.schemas import SearchRequest, StatusResponse
from app.services.suggestion_service import record_search_event

router = APIRouter(tags=["search"])


@router.post("/search", response_model=StatusResponse)
def search_event(payload: SearchRequest, db: Session = Depends(get_db)) -> dict[str, str]:
    try:
        record_search_event(
            db,
            user_id=payload.user_id,
            query=payload.query,
            selected_suggestion=payload.selected_suggestion,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    return {"status": "success", "message": "Search event recorded"}
