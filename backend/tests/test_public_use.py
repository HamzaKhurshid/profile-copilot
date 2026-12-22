"""What a stranger running this project relies on: private details stay private, their settings are honoured,
the downloaded model code is fixed, and one visitor cannot keep the model busy without limit."""

import common
import pytest
import start

from app import config, embeddings, main
from app.config import Settings, private_contact_allowed


@pytest.mark.parametrize("env, owner, allowed", [
    (None, {}, False), (None, None, False), (None, {"show_private_contact": True}, True),
    (False, {"show_private_contact": True}, False), (True, {}, True),
])
def test_contact_details_are_private_by_default(monkeypatch, env, owner, allowed):
    monkeypatch.delenv("SHOW_PRIVATE_CONTACT", raising=False)
    monkeypatch.setattr(config, "load_owner", lambda: owner)
    settings = Settings(_env_file=None) if env is None else Settings(_env_file=None, show_private_contact=env)
    assert private_contact_allowed(settings) is allowed


def test_startup_checks_the_model_named_in_env(monkeypatch):
    monkeypatch.setattr(start, "merged_env", lambda: {"OLLAMA_MODEL": "llama3.2:3b", "OLLAMA_BASE_URL": "http://elsewhere:11434"})
    assert start.ollama_target() == ("llama3.2:3b", "http://elsewhere:11434")


def test_windows_gets_a_clear_message(monkeypatch):
    monkeypatch.setattr(start.os, "name", "nt")
    assert "macOS and Linux" in start.unsupported()


def test_the_default_model_is_loaded_at_fixed_versions(monkeypatch):
    seen = {}
    monkeypatch.setattr("sentence_transformers.SentenceTransformer", lambda name, **kw: seen.update(kw, name=name))
    embeddings.Embedder(Settings(_env_file=None).embedding_model)._load()
    assert len(seen["revision"]) == 40 and len(seen["model_kwargs"]["code_revision"]) == 40 == len(seen["config_kwargs"]["code_revision"])
    embeddings.Embedder("someone/other-model")._load()
    assert seen["trust_remote_code"] is False


def test_too_many_questions_are_turned_away(client, monkeypatch):
    monkeypatch.setattr(main.get_settings(), "rate_limit_per_minute", 2)
    codes = [client.post(path, json={"message": "hi"}).status_code for path in ("/api/v1/chat", "/api/v1/chat/stream", "/api/v1/chat")]
    assert codes == [200, 200, 429]


def test_a_very_long_history_is_rejected(client):
    assert client.post("/api/v1/chat", json={"message": "hi", "history": [{"role": "user", "content": "x"}] * 41}).status_code == 422
