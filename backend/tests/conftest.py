from collections import deque

import pytest
from fastapi.testclient import TestClient

from app import main

PROFILE = {
    "embedding": {"schema": 2},
    "owner": {"short_name": "Steve", "name": "Steve Example", "pronoun": "he", "linkedin": ""},
    "github": {"username": "steve", "name": "Steve", "url": "https://github.com/steve"},
    "repositories": [{"name": "Alpha-Tools"}, {"name": "Beta"}],
}


class FakeChat:
    """Stands in for ChatService, so no model, vector store or Ollama is needed."""

    def __init__(self):
        self.error = None

    def answer(self, question, history, session_id=None):
        if self.error:
            raise self.error
        return {"answer": f"echo: {question}", "sources": [{"repository": "Alpha", "type": "repository_readme", "section": "Install", "url": "https://github.com/steve/Alpha"}], "query_type": "general"}

    def stream(self, question, history, session_id=None):
        if self.error:
            raise self.error
        yield "sources", {"sources": [{"repository": None, "type": "profile_summary", "section": "GitHub profile summary", "url": "https://github.com/steve"}], "query_type": "general"}
        yield "token", {"text": "hi"}
        yield "done", {}


class FakeLLM:
    def health(self):
        return {"status": "ok", "model": "fake"}


class FakeStore:
    def __init__(self, chunks=3):
        self.chunks = chunks

    def count(self):
        return self.chunks


@pytest.fixture
def client(monkeypatch):
    """The real routes, with fake services. TestClient is not used as a context manager, so the lifespan
    (which would load the embedding model) never runs."""
    monkeypatch.setattr(main, "read_profile", lambda: PROFILE)
    monkeypatch.setattr(main.get_settings(), "langfuse_public_key", "")  # whatever the developer's own .env says
    main.app.state.chat, main.app.state.llm, main.app.state.store = FakeChat(), FakeLLM(), FakeStore()
    main.app.state.asked = deque()  # a fresh rate-limit window for every test
    return TestClient(main.app)
