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
    }


def test_profile_falls_back_when_nothing_is_fetched_yet(client, monkeypatch):
    monkeypatch.setattr(main, "read_profile", lambda: None)
    body = client.get("/api/v1/profile").json()
    assert body["name"] == "this developer" and body["contact_url"] == ""


def test_chat_answers(client):
    reply = client.post("/api/v1/chat", json={"message": "What has he built?", "history": []})
    assert reply.status_code == 200 and reply.json()["answer"] == "echo: What has he built?"


def test_chat_rejects_an_empty_message_with_a_clean_error(client):
    reply = client.post("/api/v1/chat", json={"message": ""})
    assert reply.status_code == 422
    assert reply.json()["error"]["code"] == "invalid_request"


def test_chat_rejects_an_oversized_message(client):
    assert client.post("/api/v1/chat", json={"message": "x" * 2001}).status_code == 422


def test_chat_reports_the_model_being_down_as_503(client):
    main.app.state.chat.error = LLMUnavailable("Ollama is not running")
    reply = client.post("/api/v1/chat", json={"message": "hi"})
    assert reply.status_code == 503 and reply.json()["error"]["code"] == "llm_unavailable"


def test_chat_reports_missing_data_as_503(client):
    main.app.state.chat.error = NotReady("run start.py first")
    reply = client.post("/api/v1/chat", json={"message": "hi"})
    assert reply.status_code == 503 and reply.json()["error"]["code"] == "not_ready"


def test_stream_sends_server_sent_events(client):
    reply = client.post("/api/v1/chat/stream", json={"message": "hi"})
    assert reply.headers["content-type"].startswith("text/event-stream")
    assert "event: sources" in reply.text and 'data: {"text": "hi"}' in reply.text and "event: done" in reply.text


def test_stream_turns_a_model_failure_into_an_error_event(client):
    main.app.state.chat.error = LLMUnavailable("down")
    assert "event: error" in client.post("/api/v1/chat/stream", json={"message": "hi"}).text


def test_health_is_ok_when_everything_is_ready(client):
    body = client.get("/api/v1/health").json()
    assert body["status"] == "ok" and body["checks"]["vector_store"]["chunks"] == 3


def test_health_is_degraded_with_an_empty_index(client):
    main.app.state.store.chunks = 0
    assert client.get("/api/v1/health").json()["status"] == "degraded"


def test_a_foreign_origin_gets_no_cors_permission(client):
    reply = client.options("/api/v1/chat", headers={"Origin": "http://evil.example", "Access-Control-Request-Method": "POST"})
    assert "access-control-allow-origin" not in reply.headers


def test_the_web_origin_is_allowed(client):
    reply = client.options("/api/v1/chat", headers={"Origin": "http://127.0.0.1:3000", "Access-Control-Request-Method": "POST"})
    assert reply.headers["access-control-allow-origin"] == "http://127.0.0.1:3000"
