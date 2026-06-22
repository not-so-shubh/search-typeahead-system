from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.dependencies import get_db
from app.schemas import TrendingResponse
from app.services.trending_service import get_trending_suggestions

router = APIRouter(tags=["trending"])


@router.get("/trending", response_model=TrendingResponse)
def trending(
    prefix: str | None = Query(default=None),
    limit: int = Query(default=5),
    db: Session = Depends(get_db),
) -> dict:
    if limit < 1:
        raise HTTPException(status_code=400, detail="limit must be at least 1")
    capped_limit = min(limit, 20)
    return get_trending_suggestions(db, prefix=prefix, limit=capped_limit)
