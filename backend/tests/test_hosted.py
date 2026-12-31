"""The hosted version (AI_PROVIDER=cloudflare): its clients, its index file, the key, the daily limit and the export."""

import json

import httpx
import pytest

from app import chat as chat_module
from app import cloudflare, export_hosted, main
from app.chat import ChatService
from app.cloudflare import CloudflareEmbedder, CloudflareLLM
from app.config import Settings
from app.index_file import FileIndex, write_index
from app.llm import AllowanceUsed, LLMUnavailable
from app.retrieval import latest_repo
from app.safety import asks_about_assistant

HOSTED = Settings(_env_file=None, ai_provider="cloudflare", cloudflare_account_id="acc", cloudflare_api_token="tok")
USED_UP = httpx.Response(429, json={"errors": [{"code": 4006, "message": "you have used up your daily free allocation of 10,000 neurons"}]})
HELLO = [{"role": "user", "content": "hi"}]


@pytest.fixture(autouse=True)
def no_waiting(monkeypatch):
    monkeypatch.setattr(cloudflare, "RETRY_AFTER", 0)


def llm(handler):
    return CloudflareLLM(HOSTED, transport=httpx.MockTransport(handler))


def replies(*responses):
    """A handler that gives the responses in turn, and remembers the requests."""
    left, seen = list(responses), []

    def handler(request):
        seen.append(request)
        return left.pop(0)

    handler.seen = seen
    return handler


def good(text):
    return httpx.Response(200, json={"choices": [{"message": {"content": text}}]})


# ---------- the language model ----------

def test_chat_turns_thinking_off_and_sends_the_token():
    handler = replies(good(" off_topic "))
    assert llm(handler).chat(HELLO, max_tokens=8) == "off_topic"
    body = json.loads(handler.seen[0].content)
    assert body["chat_template_kwargs"] == {"enable_thinking": False} and body["max_tokens"] == 8
    assert handler.seen[0].headers["authorization"] == "Bearer tok"


def test_a_busy_model_is_tried_once_more_and_then_given_up():
    assert llm(replies(httpx.Response(503), good("ok"))).chat(HELLO) == "ok"
    handler = replies(httpx.Response(503), httpx.Response(503))
    with pytest.raises(LLMUnavailable):
        llm(handler).chat(HELLO)
    assert len(handler.seen) == 2


def test_the_used_up_allowance_is_recognised_and_not_retried():
    handler = replies(USED_UP)
    with pytest.raises(AllowanceUsed):
        llm(handler).chat(HELLO)
    assert len(handler.seen) == 1


def test_an_ordinary_429_is_not_the_daily_allowance():
    with pytest.raises(LLMUnavailable) as caught:
        llm(replies(httpx.Response(429, text="capacity"), httpx.Response(429, text="capacity"))).chat(HELLO)
    assert not isinstance(caught.value, AllowanceUsed)


def test_a_wrong_token_is_not_retried():
    handler = replies(httpx.Response(401, text="bad token"))
    with pytest.raises(LLMUnavailable):
        llm(handler).chat(HELLO)
    assert len(handler.seen) == 1


def test_an_empty_answer_is_a_failure():
    with pytest.raises(LLMUnavailable):
        llm(replies(good(""))).chat(HELLO)


def test_stream_yields_the_pieces_and_skips_the_rest():
    lines = [{"choices": [{"delta": {"role": "assistant"}}]}, {"choices": [{"delta": {"content": "Hel"}}]}, {"choices": [{"delta": {"content": "lo"}}]}, {"choices": [], "usage": {}}]
    text = "".join(f"data: {json.dumps(line)}\n\n" for line in lines) + "data: [DONE]\n\n"
    assert list(llm(replies(httpx.Response(200, text=text))).stream(HELLO)) == ["Hel", "lo"]


def test_stream_reports_an_error_sent_in_the_middle():
    with pytest.raises(LLMUnavailable):
        list(llm(replies(httpx.Response(200, text='data: {"error": "x"}\n\n'))).stream(HELLO))


# ---------- search ----------

def test_queries_and_documents_are_embedded_differently_and_in_order():
    def handler(request):
        texts = json.loads(request.content)["input"]
        seen.extend(texts)
        return httpx.Response(200, json={"data": [{"index": n, "embedding": [n]} for n in reversed(range(len(texts)))]})

    seen = []
    embedder = CloudflareEmbedder(HOSTED, transport=httpx.MockTransport(handler))
    assert embedder.embed_documents(["a", "b"]) == [[0], [1]] and seen == ["a", "b"]
    embedder.embed_query("c")
    assert seen[-1].startswith("Instruct: ") and seen[-1].endswith("Query: c")


@pytest.fixture
def index(tmp_path):
    path = tmp_path / "index.json"
    write_index(path, "m1", [
        {"id": "1", "text": "uses Redis", "meta": {"repo": "A", "source": "github"}, "vector": [1, 0]},
        {"id": "2", "text": "worked at X", "meta": {"repo": "", "source": "linkedin"}, "vector": [0, 2]},
        {"id": "3", "text": "Redis cache", "meta": {"repo": "B", "source": "github"}, "vector": [1, 1]},
    ])  # fmt: skip
    return path


def test_the_index_file_searches_by_cosine_with_filters(index):
    store = FileIndex(index, "m1")
    assert store.count() == 3
    hits = store.search([2, 0], 2)
    assert [h["id"] for h in hits] == ["1", "3"] and hits[0]["score"] == pytest.approx(1.0)
    assert [h["id"] for h in store.search([1, 0], 5, {"source": "linkedin"})] == ["2"]
    assert [h["id"] for h in store.keyword("Redis", 5, {"repo": "B"})] == ["3"] and store.keyword("redis", 5) == []


def test_an_index_from_another_search_model_is_refused(index):
    with pytest.raises(RuntimeError):
        FileIndex(index, "m2")


def test_a_missing_index_is_empty(tmp_path):
    store = FileIndex(tmp_path / "none.json", "m1")
    assert store.count() == 0 and store.search([1], 3) == [] and store.keyword("a", 3) == []


# ---------- the daily limit ----------

class UsedUp:
    def retrieve(self, *_):
        raise AllowanceUsed("used up")

    class store:  # noqa: N801
        count = staticmethod(lambda: 1)


def test_visitors_get_a_friendly_reply_when_the_allowance_is_used_up(monkeypatch):
    profile = {"embedding": {"schema": 2}, "owner": {"short_name": "Steve", "github_username": "steve"}, "github": {"url": "https://github.com/steve"}, "repositories": [], "skills": []}
    monkeypatch.setattr(chat_module, "read_profile", lambda: profile)
    service = ChatService(HOSTED, UsedUp(), None)
    assert "come back tomorrow" in service.answer("What has he built?", [])["answer"]
    events = list(service.stream("What has he built?", []))
    assert [name for name, _ in events] == ["sources", "token", "done"]
    assert "come back tomorrow" in events[1][1]["text"] and "https://github.com/steve" in events[1][1]["text"]


# ---------- the key ----------

ROUTES = [("post", "/api/v1/chat", {"json": {"message": "hi"}}), ("post", "/api/v1/chat/stream", {"json": {"message": "hi"}}), ("get", "/api/v1/profile", {})]


@pytest.mark.parametrize(("method", "path", "extra"), ROUTES)
def test_with_a_key_set_only_callers_that_send_it_get_through(client, monkeypatch, method, path, extra):
    monkeypatch.setattr(main, "get_settings", lambda: Settings(_env_file=None, chat_api_key="right"))
    call = getattr(client, method)
    assert call(path, **extra).status_code == 403
    assert call(path, headers={"X-API-Key": "wrong"}, **extra).status_code == 403
    assert call(path, headers={"X-API-Key": "right"}, **extra).status_code == 200


def test_a_hosted_copy_without_a_key_refuses_everyone(client, monkeypatch):
    monkeypatch.setattr(main, "get_settings", lambda: Settings(_env_file=None))
    monkeypatch.setattr(main, "is_hosted", lambda: True)
    assert client.post("/api/v1/chat", json={"message": "hi"}).status_code == 403
    assert client.post("/api/v1/chat", json={"message": "hi"}, headers={"X-API-Key": ""}).status_code == 403


# ---------- the export ----------

PROFILE = {
    "owner": {"short_name": "Steve", "github_username": "steve"},
    "github": {"email": "me@steve.dev", "url": "https://github.com/steve"}, "repositories": [], "skills": [],
    "linkedin": {"source_file": "Profile.pdf", "contact": {"emails": ["me@steve.dev"], "phones": ["+49 30 123 4567"], "links": []}},
}  # fmt: skip


def test_private_contact_details_are_uploaded_only_when_shared():
    private = json.dumps(export_hosted.public_copy(PROFILE, HOSTED, False))
    assert "me@steve.dev" not in private and "4567" not in private and "Profile.pdf" not in private
    shared = json.dumps(export_hosted.public_copy(PROFILE, HOSTED, True))
    assert "me@steve.dev" in shared and "Profile.pdf" not in shared
    assert PROFILE["github"]["email"] == "me@steve.dev"  # the local data is untouched


def test_the_deploy_folders_hold_no_secrets_and_no_local_libraries(tmp_path, index):
    export_hosted.assemble(PROFILE, HOSTED, False, deploy=tmp_path / "deploy", index=index)
    api, web = tmp_path / "deploy" / "api", tmp_path / "deploy" / "web"
    names = {p.name for p in (tmp_path / "deploy").rglob("*")}
    assert not {".env", ".env.local", "node_modules", "chroma", ".venv"} & names
    project = (api / "pyproject.toml").read_text()
    assert "fastapi" in project and "chromadb" not in project and "sentence" not in project
    assert json.loads((api / "data" / "settings.json").read_text()) == {"hosted": True, "show_private_contact": False}
    assert (api / "index.py").exists() and (web / "package.json").exists()


def test_exporting_again_keeps_the_link_to_the_hosted_project(tmp_path, index):
    for _ in range(2):
        export_hosted.assemble(PROFILE, HOSTED, False, deploy=tmp_path, index=index)
        (tmp_path / "api" / ".vercel").mkdir(exist_ok=True)
    assert (tmp_path / "api" / ".vercel").exists()


# ---------- safety ----------

@pytest.mark.parametrize("question", ["Are you Gemma?", "Is this app hosted on Vercel?", "Do you use Cloudflare?", "Is your model Gemma 4?"])
def test_questions_about_the_hosted_parts_are_refused(question):
    assert asks_about_assistant(question, "steve")


def test_the_developers_own_use_of_those_tools_is_not_refused():
    assert not asks_about_assistant("Does he use Vercel?", "steve")


# ---------- the latest project ----------

def test_the_latest_project_comes_from_the_dates_in_the_data():
    repos = [{"name": "Old", "pushed_at": "2024-01-01"}, {"name": "New", "pushed_at": "2026-05-01"}, {"name": "Undated", "pushed_at": None}]
    assert latest_repo("Tell me about Steve's latest project", repos)["name"] == "New"
    assert latest_repo("What has he built?", repos) is None and latest_repo("his latest project", []) is None
    assert latest_repo("What was his last job?", repos) is None
