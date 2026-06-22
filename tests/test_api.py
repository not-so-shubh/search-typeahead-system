from collections.abc import Generator
import gzip
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.database import Base
from app.dependencies import get_db
from app.main import app
from app.models import SearchLog
from app.services.cache_service import cache
from app.services.metrics_service import metrics
from app.services.trie import prefix_index


ADMIN_HEADERS = {"X-Admin-Token": "dev-admin-token"}


@pytest.fixture()
def client(tmp_path):
    database_url = f"sqlite:///{tmp_path / 'api.db'}"
    engine = create_engine(
        database_url, connect_args={"check_same_thread": False}, future=True
    )
    TestingSessionLocal = sessionmaker(
        bind=engine, autocommit=False, autoflush=False, future=True
    )
    Base.metadata.create_all(bind=engine)

    def override_get_db() -> Generator[Session, None, None]:
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        cache.clear()
        metrics.reset()
        prefix_index.clear()
        yield test_client, TestingSessionLocal

    app.dependency_overrides.clear()
    prefix_index.clear()
    cache.clear()


def _seed_suggestions(test_client: TestClient) -> None:
    response = test_client.post(
        "/admin/update-suggestions",
        headers=ADMIN_HEADERS,
        json={
            "suggestions": [
                {
                    "text": "iphone",
                    "category": "electronics",
                    "search_count": 100,
                    "click_count": 50,
                    "conversion_count": 10,
                    "business_boost": 0.1,
                },
                {
                    "text": "iphone 15",
                    "category": "electronics",
                    "search_count": 90,
                    "click_count": 45,
                    "conversion_count": 9,
                    "business_boost": 0.1,
                },
                {
                    "text": "iphone case",
                    "category": "accessories",
                    "search_count": 70,
                    "click_count": 30,
                    "conversion_count": 6,
                    "business_boost": 0.05,
                },
            ]
        },
    )
    assert response.status_code == 200


def test_suggest_returns_expected_suggestions(client) -> None:
    test_client, _ = client
    _seed_suggestions(test_client)

    response = test_client.get("/suggest?q=iph&limit=5")

    assert response.status_code == 200
    body = response.json()
    assert body["query"] == "iph"
    assert body["source"] == "trie"
    assert [item["text"] for item in body["suggestions"]][:2] == [
        "iphone",
        "iphone 15",
    ]


def test_suggest_uses_cache_on_second_request(client) -> None:
    test_client, _ = client
    _seed_suggestions(test_client)

    first = test_client.get("/suggest?q=iph&limit=5")
    second = test_client.get("/suggest?q=iph&limit=5")

    assert first.json()["source"] == "trie"
    assert second.json()["source"] == "cache"


def test_suggest_returns_empty_list_for_unknown_prefix(client) -> None:
    test_client, _ = client
    _seed_suggestions(test_client)

    response = test_client.get("/suggest?q=zzz&limit=5")

    assert response.status_code == 200
    assert response.json()["suggestions"] == []


def test_suggest_fuzzy_returns_sample_typo_match(client) -> None:
    test_client, _ = client
    _seed_suggestions(test_client)

    response = test_client.get("/suggest?q=iphnoe&limit=5&fuzzy=true")

    assert response.status_code == 200
    assert response.json()["suggestions"][0]["text"] == "iphone"


def test_suggest_fuzzy_is_disabled_by_default(client) -> None:
    test_client, _ = client
    _seed_suggestions(test_client)

    response = test_client.get("/suggest?q=iphnoe&limit=5")

    assert response.status_code == 200
    assert response.json()["suggestions"] == []


def test_search_records_event(client) -> None:
    test_client, TestingSessionLocal = client

    response = test_client.post(
        "/search",
        json={
            "user_id": "12345",
            "query": "iphone case",
            "selected_suggestion": "iphone case",
        },
    )

    assert response.status_code == 200
    with TestingSessionLocal() as db:
        assert db.query(SearchLog).count() == 1
        assert db.query(SearchLog).first().normalized_query == "iphone case"


def test_trending_returns_recent_search_data(client) -> None:
    test_client, _ = client
    for query in ["iphone case", "iphone case", "iphone", "ipad"]:
        response = test_client.post(
            "/search",
            json={"user_id": "12345", "query": query, "selected_suggestion": query},
        )
        assert response.status_code == 200

    response = test_client.get("/trending?prefix=iph&limit=5")

    assert response.status_code == 200
    body = response.json()
    assert body["prefix"] == "iph"
    assert body["suggestions"][0] == {"text": "iphone case", "trend_score": 1.0}


def test_admin_update_fails_without_token(client) -> None:
    test_client, _ = client

    response = test_client.post(
        "/admin/update-suggestions",
        json={
            "suggestions": [
                {
                    "text": "macbook air",
                    "category": "electronics",
                    "search_count": 50,
                    "click_count": 20,
                    "conversion_count": 5,
                    "business_boost": 0.05,
                }
            ]
        },
    )

    assert response.status_code == 401
    assert response.json()["detail"] == "Unauthorized admin request"


def test_admin_update_succeeds_with_token(client) -> None:
    test_client, _ = client

    response = test_client.post(
        "/admin/update-suggestions",
        headers=ADMIN_HEADERS,
        json={
            "suggestions": [
                {
                    "text": "macbook air",
                    "category": "electronics",
                    "search_count": 50,
                    "click_count": 20,
                    "conversion_count": 5,
                    "business_boost": 0.05,
                }
            ]
        },
    )
    suggest_response = test_client.get("/suggest?q=mac&limit=5")

    assert response.status_code == 200
    assert response.json()["updated_count"] == 1
    assert suggest_response.json()["suggestions"][0]["text"] == "macbook air"


def test_admin_import_orcas_succeeds_with_token(client, tmp_path: Path) -> None:
    test_client, _ = client
    input_file = tmp_path / "orcas.tsv.gz"
    with gzip.open(input_file, mode="wt", encoding="utf-8") as file:
        file.write("query_id\tquery_text\tdocument_id\turl\n")
        file.write("1\tgithub\tD1\thttps://github.com\n")
        file.write("2\tgithub\tD2\thttps://desktop.github.com\n")
        file.write("3\tgitlab\tD3\thttps://gitlab.com\n")

    response = test_client.post(
        "/admin/import-orcas",
        headers=ADMIN_HEADERS,
        json={
            "input_path": str(input_file),
            "min_count": 1,
            "top_n": 10,
            "track_unique_docs": True,
            "batch_size": 2,
        },
    )
    suggest_response = test_client.get("/suggest?q=git&limit=5")

    assert response.status_code == 200
    assert response.json()["status"] == "success"
    assert response.json()["suggestions_imported"] == 2
    assert suggest_response.json()["suggestions"][0]["text"] == "github"


def test_fuzzy_returns_orcas_typo_match(client, tmp_path: Path) -> None:
    test_client, _ = client
    input_file = tmp_path / "orcas-fuzzy.tsv.gz"
    with gzip.open(input_file, mode="wt", encoding="utf-8") as file:
        file.write("1\tgithub\tD1\thttps://github.com\n")
        file.write("2\tgithub\tD2\thttps://desktop.github.com\n")
        file.write("3\tgitlab\tD3\thttps://gitlab.com\n")

    response = test_client.post(
        "/admin/import-orcas",
        headers=ADMIN_HEADERS,
        json={"input_path": str(input_file), "track_unique_docs": True},
    )
    suggest_response = test_client.get("/suggest?q=githb&limit=5&fuzzy=true")

    assert response.status_code == 200
    assert suggest_response.status_code == 200
    assert suggest_response.json()["suggestions"][0]["text"] == "github"


def test_health_returns_ok(client) -> None:
    test_client, _ = client

    response = test_client.get("/health")

    assert response.status_code == 200
    assert response.json()["status"] == "ok"
