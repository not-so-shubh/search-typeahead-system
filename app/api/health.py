from fastapi import APIRouter

from app.schemas import HealthResponse, MetricsResponse
from app.services.cache_service import cache
from app.services.metrics_service import metrics
from app.services.trie import prefix_index

router = APIRouter(tags=["system"])


@router.get("/health", response_model=HealthResponse)
def health() -> dict[str, bool | str]:
    return {
        "status": "ok",
        "trie_loaded": prefix_index.is_loaded,
        "cache_enabled": cache is not None,
    }


@router.get("/metrics", response_model=MetricsResponse)
def metrics_endpoint() -> dict[str, int]:
    return metrics.snapshot()
