"""HTTP contract of the API endpoints, with Postgres, Redis and OpenAI faked."""

import json
from datetime import datetime, timezone
from decimal import Decimal

SNAPSHOT_TIME = datetime(2026, 12, 6, 12, 0, tzinfo=timezone.utc)


def test_health_returns_ok(client):
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_prices_returns_latest_snapshot_per_token(client, fake_db):
    # Postgres returns NUMERIC columns as Decimal: the API must convert them
    fake_db([[
        ("BTC", "Bitcoin", Decimal("97123.45"), Decimal("1.9e12"), None, Decimal("1.25"), SNAPSHOT_TIME),
    ]])

    response = client.get("/prices")

    assert response.status_code == 200
    assert response.json() == [{
        "symbol": "BTC",
        "name": "Bitcoin",
        "price_usd": 97123.45,
        "market_cap": 1.9e12,
        "volume_24h": None,
        "change_24h": 1.25,
        "scraped_at": "2026-12-06T12:00:00+00:00",
    }]


def test_history_rejects_unknown_period(client):
    response = client.get("/prices/BTC/history", params={"period": "5y"})

    assert response.status_code == 400
    assert "Invalid period" in response.json()["detail"]


def test_history_is_served_from_cache_without_database(client, main_module, monkeypatch):
    cached = [{"price_usd": 1.0, "scraped_at": "2026-12-06T12:00:00+00:00"}]
    main_module.redis_client.setex("history:BTC:24h", 300, json.dumps(cached))

    def no_database():
        raise AssertionError("a cached history must not query Postgres")

    monkeypatch.setattr(main_module, "get_postgres_connection", no_database)

    response = client.get("/prices/btc/history", params={"period": "24h"})

    assert response.status_code == 200
    assert response.json() == cached


def test_news_falls_back_to_general_news_when_token_has_none(client, fake_db):
    general_news = [("ETF inflows rise", "CoinDesk", "https://example.com/a", SNAPSHOT_TIME)]
    connection = fake_db([[], general_news])  # 1st query: BTC news, 2nd: all news

    response = client.get("/news", params={"symbol": "btc"})

    assert response.status_code == 200
    body = response.json()
    assert body["filtered"] is False
    assert body["symbol"] == "BTC"
    assert [a["title"] for a in body["articles"]] == ["ETF inflows rise"]
    assert connection.closed


def test_stats_counts(client, fake_db):
    fake_db([[(8, 1304, 33, 33, SNAPSHOT_TIME)]])

    response = client.get("/stats")

    assert response.status_code == 200
    assert response.json() == {
        "total_tokens": 8,
        "total_price_snapshots": 1304,
        "total_news_articles": 33,
        "total_embeddings": 33,
        "last_update": "2026-12-06T12:00:00+00:00",
    }


def test_ask_rejects_blank_question(client):
    response = client.post("/ask", json={"question": "   "})

    assert response.status_code == 400


def test_ask_returns_answer_and_sources(client, main_module, monkeypatch):
    sources = [{"title": "ETF inflows rise", "source": "CoinDesk",
                "published_at": "2026-12-06 12:00:00+00:00", "distance": 0.5072}]
    monkeypatch.setattr(main_module, "ask", lambda q: {"answer": "Bitcoin rose.", "sources": sources})

    response = client.post("/ask", json={"question": "What happened to Bitcoin?"})

    assert response.status_code == 200
    assert response.json() == {"answer": "Bitcoin rose.", "sources": sources}
