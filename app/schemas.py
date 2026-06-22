from typing import Literal

from pydantic import BaseModel, Field


class SuggestionItem(BaseModel):
    text: str
    score: float = Field(ge=0.0, le=1.0)


class SuggestResponse(BaseModel):
    query: str
    suggestions: list[SuggestionItem]
    source: Literal["cache", "trie"]


class SearchRequest(BaseModel):
    user_id: str = Field(min_length=1, max_length=128)
    query: str = Field(min_length=1, max_length=500)
    selected_suggestion: str | None = Field(default=None, max_length=500)


class StatusResponse(BaseModel):
    status: str
    message: str


class TrendingItem(BaseModel):
    text: str
    trend_score: float = Field(ge=0.0, le=1.0)


class TrendingResponse(BaseModel):
    prefix: str
    suggestions: list[TrendingItem]


class AdminSuggestionUpsert(BaseModel):
    text: str = Field(min_length=1, max_length=255)
    category: str | None = Field(default=None, max_length=100)
    search_count: int = Field(default=0, ge=0)
    click_count: int = Field(default=0, ge=0)
    conversion_count: int = Field(default=0, ge=0)
    business_boost: float = Field(default=0.0, ge=0.0, le=1.0)


class AdminUpdateRequest(BaseModel):
    suggestions: list[AdminSuggestionUpsert] = Field(min_length=1)


class AdminUpdateResponse(BaseModel):
    status: str
    updated_count: int


class RebuildIndexResponse(BaseModel):
    status: str
    message: str
    suggestion_count: int


class OrcasImportRequest(BaseModel):
    input_path: str = Field(default="data/orcas.tsv.gz", min_length=1)
    max_rows: int | None = Field(default=None, ge=1)
    min_count: int = Field(default=1, ge=1)
    top_n: int | None = Field(default=None, ge=1)
    track_unique_docs: bool = False
    batch_size: int = Field(default=1000, ge=1)


class OrcasImportResponse(BaseModel):
    status: str
    input_file: str
    rows_processed: int
    malformed_rows: int
    unique_queries: int
    suggestions_imported: int
    min_count: int
    top_n: int | None
    trie_rebuilt: bool


class HealthResponse(BaseModel):
    status: str
    trie_loaded: bool
    cache_enabled: bool


class MetricsResponse(BaseModel):
    suggest_requests: int
    cache_hits: int
    cache_misses: int
    search_events: int
    admin_updates: int
    trie_rebuilds: int
    trending_requests: int
