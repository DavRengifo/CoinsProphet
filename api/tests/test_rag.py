"""RAG pipeline logic (rag.ask), with the embedding, search and LLM calls faked."""

from datetime import datetime, timezone

import rag

PUBLISHED = datetime(2026, 12, 6, 12, 0, tzinfo=timezone.utc)


def article(title, distance, content="Body"):
    return {"title": title, "content": content, "url": "https://example.com/" + title,
            "source": "CoinDesk", "published_at": PUBLISHED, "distance": distance}


def test_ask_stops_when_the_question_cannot_be_embedded(monkeypatch):
    monkeypatch.setattr(rag, "embed_question", lambda q: None)

    result = rag.ask("What happened to Bitcoin?")

    assert result == {"answer": "Sorry, I couldn't process your question.", "sources": []}


def test_ask_stops_when_no_article_is_found(monkeypatch):
    monkeypatch.setattr(rag, "embed_question", lambda q: [0.1, 0.2])
    monkeypatch.setattr(rag, "search_similar_news", lambda embedding: [])

    result = rag.ask("What happened to Bitcoin?")

    assert result["sources"] == []
    assert "couldn't find relevant news" in result["answer"]


def test_ask_returns_answer_with_formatted_sources(monkeypatch):
    articles = [article("A", 0.123456), article("B", 0.5)]
    monkeypatch.setattr(rag, "embed_question", lambda q: [0.1, 0.2])
    monkeypatch.setattr(rag, "search_similar_news", lambda embedding: articles)
    monkeypatch.setattr(rag, "generate_answer", lambda q, arts: "Bitcoin rose.")

    result = rag.ask("What happened to Bitcoin?")

    assert result["answer"] == "Bitcoin rose."
    assert result["sources"] == [
        {"title": "A", "source": "CoinDesk", "published_at": str(PUBLISHED), "distance": 0.1235},
        {"title": "B", "source": "CoinDesk", "published_at": str(PUBLISHED), "distance": 0.5},
    ]


def test_build_context_numbers_articles_and_handles_missing_content():
    context = rag.build_context([article("A", 0.1), article("B", 0.2, content=None)])

    assert "Article 1" in context and "Title: A" in context
    assert "Article 2" in context and "No content available." in context
