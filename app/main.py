import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.api import admin, health, search, suggest, trending
from app.config import settings
from app.database import SessionLocal, init_db
from app.services.suggestion_service import rebuild_trie_from_db


logging.basicConfig(
    level=getattr(logging, settings.log_level.upper(), logging.INFO),
    format="%(asctime)s %(levelname)s %(name)s - %(message)s",
)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    with SessionLocal() as db:
        count = rebuild_trie_from_db(db)
    logger.info("Application startup complete trie_suggestions=%s", count)
    yield


app = FastAPI(
    title=settings.app_name,
    description="Trie-backed search typeahead/autocomplete demo service.",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def request_logging_and_rate_limit_placeholder(request: Request, call_next):
    logger.info("Request received method=%s path=%s", request.method, request.url.path)
    # Production rate limiting would plug in here, typically with Redis-backed
    # counters keyed by IP, user, token, and route.
    response = await call_next(request)
    return response


@app.get("/", tags=["system"])
def root() -> dict[str, str]:
    return {
        "message": "Search Typeahead System is running",
        "docs": "/docs",
        "demo": "/demo",
    }


app.include_router(suggest.router)
app.include_router(search.router)
app.include_router(trending.router)
app.include_router(admin.router)
app.include_router(health.router)

frontend_dir = Path(__file__).resolve().parents[1] / "frontend"
if frontend_dir.exists():
    app.mount("/demo", StaticFiles(directory=str(frontend_dir), html=True), name="demo")
