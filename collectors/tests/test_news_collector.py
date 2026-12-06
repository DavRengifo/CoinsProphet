"""News collection: symbol detection and deduplication of article downloads."""

import pytest
import redis

import news_collector


class FakeRedis:
    """SET with NX (only if absent), as used for URL deduplication."""

    def __init__(self):
        self.store = {}

    def set(self, key, value, nx=False, ex=None):
        if nx and key in self.store:
            return None
        self.store[key] = value
        return True


class BrokenRedis:
    def set(self, *args, **kwargs):
        raise redis.exceptions.ConnectionError("redis is down")


def rss_article(title, url="https://example.com/a"):
    return {"title": title, "url": url, "source": "CoinDesk",
            "published_at": "2026-12-06T12:00:00+00:00", "symbol": None}


@pytest.fixture
def collector(monkeypatch):
    collector = news_collector.NewsCollector()
    collector.redis_client = FakeRedis()
    collector.downloads = []

    def fake_download(url):
        collector.downloads.append(url)
        return "Full article text"

    monkeypatch.setattr(collector, "fetch_article_content", fake_download)
    return collector


def test_symbol_detection_matches_whole_words_only(collector, monkeypatch):
    monkeypatch.setattr(collector, "fetch_news", lambda: [
        rss_article("Cardano rallies after upgrade", "https://example.com/1"),
        rss_article("ADAM token launches on a new chain", "https://example.com/2"),
        rss_article("SOL holders stake more", "https://example.com/3"),
    ])

    symbols = [a["symbol"] for a in collector.fetch()]

    assert symbols == ["ADA", None, "SOL"]          # "ADAM" must not match "ADA"


def test_known_article_is_not_downloaded_again(collector, monkeypatch):
    monkeypatch.setattr(collector, "fetch_news", lambda: [rss_article("Bitcoin hits a record")])

    first = collector.fetch()
    second = collector.fetch()

    assert collector.downloads == ["https://example.com/a"]
    assert first[0]["content"] == "Full article text"
    # Still sent, so that the worker can attach its token, but without content
    assert second[0]["content"] is None
    assert second[0]["symbol"] == "BTC"


def test_articles_are_still_downloaded_when_redis_is_down(collector, monkeypatch):
    collector.redis_client = BrokenRedis()
    monkeypatch.setattr(collector, "fetch_news", lambda: [rss_article("Bitcoin hits a record")])

    articles = collector.fetch()

    assert articles[0]["content"] == "Full article text"
