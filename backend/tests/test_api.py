from app import main
from app.chat import NotReady
from app.llm import LLMUnavailable


def test_profile_returns_only_the_public_view(client):
    body = client.get("/api/v1/profile").json()
    assert body == {
        "name": "Steve",
        "full_name": "Steve Example",
        "heading_object": "him",
        "heading_possessive": "his",
        "contact_label": "GitHub",
        "contact_url": "https://github.com/steve",
        "questions_recorded": False,
    }


def test_profile_falls_back_when_nothing_is_fetched_yet(client, monkeypatch):
    monkeypatch.setattr(main, "read_profile", lambda: None)
    body = client.get("/api/v1/profile").json()
    assert body["name"] == "this developer" and body["contact_url"] == ""


def test_chat_answers(client):
    reply = client.post("/api/v1/chat", json={"message": "What has he built?", "history": []})
    assert reply.status_code == 200 and reply.json()["answer"] == "echo: What has he built?"


def test_chat_shows_only_the_answer_and_plain_links(client):
    body = client.post("/api/v1/chat", json={"message": "hi"}).json()
    assert set(body) == {"answer", "sources"}  # no query_type
    assert body["sources"] == [{"name": "Alpha", "url": "https://github.com/steve/Alpha"}]  # no document type or section


def test_chat_rejects_an_empty_message_with_a_clean_error(client):
    reply = client.post("/api/v1/chat", json={"message": ""})
    assert reply.status_code == 422
    body = reply.json()["error"]
    assert body["code"] == "invalid_request" and "String should" not in body["message"]  # no validation-library wording


def test_chat_rejects_an_oversized_message(client):
    assert client.post("/api/v1/chat", json={"message": "x" * 2001}).status_code == 422


def test_a_failure_is_the_same_vague_503_whatever_the_cause(client):
    for cause in (LLMUnavailable("Ollama could not answer. Is it running with `qwen3:8b` pulled?"), NotReady("run python3 start.py")):
        main.app.state.chat.error = cause
        reply = client.post("/api/v1/chat", json={"message": "hi"})
        assert reply.status_code == 503
        assert reply.json() == {"error": {"code": "unavailable", "message": "The assistant is unavailable right now."}}
        assert "qwen" not in reply.text.lower() and "ollama" not in reply.text.lower() and "start.py" not in reply.text


def test_stream_sends_server_sent_events(client):
    reply = client.post("/api/v1/chat/stream", json={"message": "hi"})
    assert reply.headers["content-type"].startswith("text/event-stream")
    assert "event: sources" in reply.text and 'data: {"text": "hi"}' in reply.text and "event: done" in reply.text
    assert "query_type" not in reply.text and "profile_summary" not in reply.text and "section" not in reply.text
    assert '"name": "GitHub profile"' in reply.text  # a source without a repository is named for the visitor


def test_stream_turns_a_model_failure_into_a_vague_error_event(client):
    main.app.state.chat.error = LLMUnavailable("Ollama could not answer (ConnectError). qwen3:8b")
    text = client.post("/api/v1/chat/stream", json={"message": "hi"}).text
    assert "event: error" in text and "The assistant is unavailable right now." in text
    assert "qwen" not in text.lower() and "ollama" not in text.lower()


def test_health_says_only_ok_or_degraded(client):
    assert client.get("/api/v1/health").json() == {"status": "ok"}


def test_health_is_degraded_with_an_empty_index_and_does_not_say_why(client):
    main.app.state.store.chunks = 0
    reply = client.get("/api/v1/health")
    assert reply.json() == {"status": "degraded"}
    assert "chunk" not in reply.text and "model" not in reply.text


def test_the_api_description_pages_are_not_served(client):
    for path in ("/docs", "/redoc", "/openapi.json"):
        assert client.get(path).status_code == 404


def test_a_foreign_origin_gets_no_cors_permission(client):
    reply = client.options("/api/v1/chat", headers={"Origin": "http://evil.example", "Access-Control-Request-Method": "POST"})
    assert "access-control-allow-origin" not in reply.headers


def test_the_web_origin_is_allowed(client):
    reply = client.options("/api/v1/chat", headers={"Origin": "http://127.0.0.1:3000", "Access-Control-Request-Method": "POST"})
    assert reply.headers["access-control-allow-origin"] == "http://127.0.0.1:3000"
