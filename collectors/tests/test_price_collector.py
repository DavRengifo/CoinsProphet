"""Price collection: fallback from the CoinGecko API to the scraper service."""

import pandas as pd

import price_collector


def test_falls_back_to_the_scraper_when_coingecko_fails(monkeypatch):
    collector = price_collector.PriceCollector()
    scraped = pd.DataFrame([{"Name": "Bitcoin", "Symbol": "BTC", "Price": 97000.0}])

    def coingecko_down():
        raise ConnectionError("CoinGecko unreachable")

    monkeypatch.setattr(collector, "fetch_from_coingecko", coingecko_down)
    monkeypatch.setattr(collector, "fetch_from_scraper", lambda: scraped)

    assert collector.fetch_price_data() is scraped


def test_uses_coingecko_when_it_answers(monkeypatch):
    collector = price_collector.PriceCollector()
    api_data = pd.DataFrame([{"Name": "Bitcoin", "Symbol": "BTC", "Price": 97000.0}])

    def scraper_must_not_be_called():
        raise AssertionError("the scraper is only a fallback")

    monkeypatch.setattr(collector, "fetch_from_coingecko", lambda: api_data)
    monkeypatch.setattr(collector, "fetch_from_scraper", scraper_must_not_be_called)

    assert collector.fetch_price_data() is api_data
