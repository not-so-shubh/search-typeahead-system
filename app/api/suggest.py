from fastapi import APIRouter, HTTPException, Query

from app.schemas import SuggestResponse
from app.services.suggestion_service import get_suggestions

router = APIRouter(tags=["suggestions"])


@router.get("/suggest", response_model=SuggestResponse)
def suggest(
    q: str | None = Query(default=None),
    limit: int = Query(default=5),
    fuzzy: bool = Query(default=False),
) -> dict:
    if q is None:
        raise HTTPException(status_code=400, detail="Query parameter q is required")
    if limit < 1:
        raise HTTPException(status_code=400, detail="limit must be at least 1")

    capped_limit = min(limit, 20)
    return get_suggestions(q, capped_limit, fuzzy=fuzzy)
