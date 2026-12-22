"""What a stranger running this project relies on: private details stay private, their settings are honoured,
the downloaded model code is fixed, and one visitor cannot keep the model busy without limit."""

import common
import pytest
import setup_owner
import start

from app import config, embeddings, main
from app.config import Settings, private_contact_allowed
from app.linkedin.compare import differences
from app.safety import redact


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


@pytest.mark.parametrize("text", ["call 0300 1234567", "Tel: 030 1234 5678", "my number is 03001234567", "ring 020-7946-0958",
                                  "WhatsApp: 98765 43210", "Phone 8765 4321 after six"])
def test_local_phone_numbers_of_other_people_are_removed(text):
    assert "[removed]" in redact(text)


@pytest.mark.parametrize("text", ["released 2024-01-15", "version 0.12.3", "port 8000 and 11434", "id 201015809", "call(100000000)",
                                  "see /v/0300123456789", "a mobile app with 1500000 users", "0x00000000000"])
def test_other_numbers_are_left_alone(text):
    assert redact(text) == text


def test_the_owners_own_local_number_survives():
    assert redact("call 0300 1234567 or 0301 7654321", ["0300 1234567"]) == "call 0300 1234567 or [removed]"


@pytest.mark.parametrize("name, first", [("The Octocat", "Octocat"), ("Dr. Jane Roe", "Jane"), ("M. Ali Khan", "Ali"),
                                         ("Sam Example", "Sam"), ("octocat", "octocat"), ("The", "The")])
def test_the_default_first_name_skips_titles_and_initials(name, first):
    assert setup_owner.first_name(name) == first


def test_accents_do_not_count_as_a_difference():
    profile = {"owner": {}, "github": {"name": "Jose Alvarez", "location": "Zurich"}, "linkedin": {"name": "José Álvarez", "location": "Zürich"}}
    assert differences(profile) == []


@pytest.mark.parametrize("text", ["+44 (0)20 7946 0958", "0044 20 7946 0958", "(0300) 1234567", "06 12 34 56 78", "Contact: 8765 4321",
                                  "phone number is 98765 43210", "01632 960 983", "mobile no. 3001234567"])
def test_more_ways_of_writing_a_phone_number(text):
    assert "[removed]" in redact(text)


@pytest.mark.parametrize("text", ["ISBN 0306406152", "order 0100200300", "build 0123 4567 8901", "call 2024-01-15", "contact 3 of 12"])
def test_identifiers_that_start_with_zero_are_left_alone(text):
    assert redact(text) == text


def test_the_label_stays_when_the_number_goes():
    assert redact("Contact: 8765 4321 today") == "Contact: [removed] today"


def test_a_github_name_of_only_spaces_does_not_crash_setup():
    assert setup_owner.first_name("   ") == ""
