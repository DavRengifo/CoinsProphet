"""
Shared test setup for the API.

The API modules import each other as top-level modules (``from rag import ask``),
exactly as inside the Docker image where /app is the working directory, so the
api/ folder is put on sys.path. Every outside dependency (Postgres, Redis,
OpenAI) is replaced by an in-memory fake: the tests need no network and no key.
"""

import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

# rag.py creates the OpenAI client at import time and only needs a non-empty key.
# No test reaches OpenAI: every call is replaced by a fake.
os.environ.setdefault("OPENAI_API_KEY", "test-key")


class FakeRedis:
    """The few Redis commands the API uses, backed by a dict."""

    def __init__(self):
        self.store = {}

    def get(self, key):
        return self.store.get(key)

    def setex(self, key, ttl, value):
        self.store[key] = value

    def delete(self, key):
        self.store.pop(key, None)


class FakeCursor:
    """Returns the scripted results, one per execute() call, in order."""

    def __init__(self, results):
        self.results = list(results)
        self.current = None
        self.queries = []

    def execute(self, query, params=None):
        self.queries.append((query, params))
        self.current = self.results.pop(0) if self.results else []

    def fetchall(self):
        return self.current

    def fetchone(self):
        return self.current[0] if self.current else None

    def close(self):
        pass


class FakeConnection:
    def __init__(self, results):
        self.cursor_obj = FakeCursor(results)
        self.closed = False

    def cursor(self):
        return self.cursor_obj

    def commit(self):
        pass

    def close(self):
        self.closed = True


@pytest.fixture
def main_module(monkeypatch):
    """The FastAPI module with a fake Redis client."""
    import main

    monkeypatch.setattr(main, "redis_client", FakeRedis())
    return main


@pytest.fixture
def client(main_module):
    from fastapi.testclient import TestClient

    return TestClient(main_module.app)


@pytest.fixture
def fake_db(main_module, monkeypatch):
    """
    Replace the Postgres connection. Call it with the list of results that the
    successive SQL queries must return; it gives back the fake connection.
    """

    def install(results):
        connection = FakeConnection(results)
        monkeypatch.setattr(main_module, "get_postgres_connection", lambda: connection)
        return connection

    return install
