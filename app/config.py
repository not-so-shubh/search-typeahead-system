from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "Search Typeahead System"
    database_url: str = "sqlite:///./typeahead.db"
    cache_backend: str = "memory"
    redis_url: str = "redis://localhost:6379/0"
    admin_token: str = "dev-admin-token"
    suggestion_cache_ttl_seconds: int = 300
    trending_cache_ttl_seconds: int = 60
    trie_top_k: int = 20
    log_level: str = "INFO"

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8")


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
