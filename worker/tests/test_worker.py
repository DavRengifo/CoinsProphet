"""Processing of the Redis tasks by the worker, with Postgres and OpenAI faked."""

import json
import math
import uuid

import pandas as pd
import pytest

import worker


class FakeDatabase:
    """
    Minimal Postgres stand-in for the queries the worker runs.
    It keeps tokens, news (unique on url) and embeddings in memory.
    """

    def __init__(self, tokens=None, news=None, embedded_news_ids=()):
        self.tokens = dict(tokens or {})          # symbol -> id
        self.news = dict(news or {})              # url -> id
        self.embeddings = [(news_id, None) for news_id in embedded_news_ids]
        self.snapshots = []
        self.committed = False
        self.closed = False
        self._last = None

    # connection API
    def cursor(self):
        return self

    def commit(self):
        self.committed = True

    def rollback(self):
        pass

    def close(self):
        self.closed = True

    # cursor API
    def execute(self, query, params=None):
        sql = " ".join(query.split())
        if sql.startswith("SELECT id FROM tokens"):
            token_id = self.tokens.get(params[0])
            self._last = (token_id,) if token_id else None
        elif sql.startswith("INSERT INTO tokens"):
            symbol = params[0]
            self.tokens.setdefault(symbol, uuid.uuid4())
            self._last = (self.tokens[symbol],)
        elif sql.startswith("INSERT INTO news"):
            url = params[3]
            self.news.setdefault(url, uuid.uuid4())
            self._last = (self.news[url],)        # ON CONFLICT DO UPDATE: id in both cases
        elif sql.startswith("SELECT 1 FROM embeddings_news"):
            found = any(news_id == params[0] for news_id, _ in self.embeddings)
            self._last = (1,) if found else None
        elif sql.startswith("INSERT INTO embeddings_news"):
            self.embeddings.append((params[0], params[1]))
            self._last = None
        elif sql.startswith("INSERT INTO price_snapshots"):
            self.snapshots.append(params)
            self._last = None
        else:
            raise AssertionError(f"unexpected query: {sql}")

    def fetchone(self):
        return self._last


@pytest.fixture
def embedding_calls(monkeypatch):
    """Record the texts sent to OpenAI and return a fake vector."""
    calls = []

    def fake_generate_embedding(text):
        calls.append(text)
        return [0.0] * 1536

    monkeypatch.setattr(worker, "generate_embedding", fake_generate_embedding)
    return calls


def use_database(monkeypatch, database):
    monkeypatch.setattr(worker, "get_postgres_connection", lambda: database)


def news_payload(*articles):
    return json.dumps([
        {"title": title, "url": url, "source": "CoinDesk",
         "published_at": "2026-12-06T12:00:00+00:00", "symbol": None, "content": content}
        for title, url, content in articles
    ])


def test_new_article_is_embedded_once(monkeypatch, embedding_calls):
    database = FakeDatabase()
    use_database(monkeypatch, database)

    worker.process_news_task(news_payload(("ETF inflows rise", "https://example.com/a", "Body")))

    assert embedding_calls == ["ETF inflows rise Body"]
    assert len(database.embeddings) == 1
    assert database.committed


def test_known_article_is_not_embedded_again(monkeypatch, embedding_calls):
    # Regression test: the collector re-sends the same RSS articles every
    # 15 minutes. They used to be embedded again on every cycle.
    news_id = uuid.uuid4()
    database = FakeDatabase(news={"https://example.com/a": news_id}, embedded_news_ids=[news_id])
    use_database(monkeypatch, database)

    worker.process_news_task(news_payload(("ETF inflows rise", "https://example.com/a", None)))

    assert embedding_calls == []
    assert len(database.embeddings) == 1


def test_same_article_sent_twice_is_embedded_once(monkeypatch, embedding_calls):
    database = FakeDatabase()
    use_database(monkeypatch, database)
    payload = news_payload(("ETF inflows rise", "https://example.com/a", "Body"))

    worker.process_news_task(payload)
    worker.process_news_task(payload)

    assert len(embedding_calls) == 1
    assert len(database.embeddings) == 1


def test_article_without_content_is_embedded_from_its_title(monkeypatch, embedding_calls):
    database = FakeDatabase()
    use_database(monkeypatch, database)

    worker.process_news_task(news_payload(("ETF inflows rise", "https://example.com/a", None)))

    assert embedding_calls == ["ETF inflows rise"]          # not "ETF inflows rise None"


def test_price_payload_from_the_collector_is_stored(monkeypatch):
    # Same serialisation as PriceCollector.send_to_redis()
    frame = pd.DataFrame([
        {"Name": "Bitcoin", "Symbol": "BTC", "Price": 97123.45, "MarketCap": 1.9e12,
         "Volume24h": 3.1e10, "Change24h": 1.25, "Date": pd.Timestamp("2026-12-06T12:00:00Z")},
        {"Name": "Polkadot", "Symbol": "DOT", "Price": 4.2, "MarketCap": float("nan"),
         "Volume24h": None, "Change24h": None, "Date": pd.Timestamp("2026-12-06T12:00:00Z")},
    ])
    database = FakeDatabase()
    use_database(monkeypatch, database)

    worker.process_price_task(frame.to_json(orient="records", date_format="iso"))

    assert database.committed
    assert set(database.tokens) == {"BTC", "DOT"}
    btc, dot = database.snapshots
    assert btc[1] == 97123.45 and btc[6] == "coinmarketcap"
    assert pd.Timestamp(btc[5]) == pd.Timestamp("2026-12-06T12:00:00Z")
    # Missing values must reach Postgres as NULL, never as NaN
    assert dot[2] is None and dot[3] is None and dot[4] is None
    assert not any(isinstance(v, float) and math.isnan(v) for v in dot)
