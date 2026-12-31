"""Records of each question (Langfuse): complete when on, harmless when off or failing, and never with private details.
The real Langfuse client is used, but its records are kept in memory, so nothing is sent."""

import json
import time
from itertools import count

import httpx
import pytest
from langfuse import Langfuse
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from app import chat as chat_module
from app import main
from app.chat import ChatService
from app.cloudflare import CloudflareLLM
from app.config import Settings
from app.llm import LLMUnavailable, OllamaLLM
from app.retrieval import Retriever
from app.tracing import NO_TRACE, Tracer, build_tracer, mask

PROFILE = {
    "embedding": {"schema": 2},
    "owner": {"short_name": "Steve", "github_username": "steve", "pronoun": "he", "linkedin": ""},
    "github": {"username": "steve", "name": "Steve", "url": "https://github.com/steve", "followers": 3, "following": 1, "location": "Berlin", "organizations": []},
    "stats": {"repositories": 1, "total_stars": 0, "top_languages": ["C"], "top_repositories": []},
    "repositories": [{"name": "Alpha-Tools", "description": "x", "languages": {}, "stars": 0, "url": "u", "topics": []}],
    "skills": [],
}
ANSWER = "Steve is a developer in Berlin."
numbers = count()


class FakeLLM:
    model = "fake-model"

    def __init__(self, error=None):
        self.error = error

    def chat(self, messages, max_tokens=None, usage=None):
        if usage is not None:
            usage.update(input=7, output=1)
        return "profile" if max_tokens else ANSWER

    def stream(self, messages, usage=None):
        yield ANSWER[:10]
        if self.error:
            raise self.error
        yield ANSWER[10:]
        if usage is not None:
            usage.update(input=100, output=9)


class FakeEmbedder:
    model_name = "fake-embedder"

    def embed_query(self, text):
        return [0.1, 0.2]


class FakeStore:
    def count(self):
        return 1

    def search(self, *_):
        return [{"id": "1", "text": "Alpha-Tools is a tool.", "score": 0.9, "meta": {"repo": "Alpha-Tools", "doc_type": "repository_summary", "section": "Summary", "url": "u"}}]

    def keyword(self, *_):
        return []


@pytest.fixture
def records():
    """(client, a function that returns the finished steps by name)"""
    memory = InMemorySpanExporter()
    client = Langfuse(public_key=f"pk-test-{next(numbers)}", secret_key="sk", base_url="http://127.0.0.1:9", mask=mask, tracer_provider=TracerProvider(), span_exporter=memory)

    def finished():
        client.flush()
        return {s.name: dict(s.attributes) for s in memory.get_finished_spans()}

    return client, finished


@pytest.fixture
def service(monkeypatch):
    monkeypatch.setattr(chat_module, "read_profile", lambda: PROFILE)

    def build(tracer=None, llm=None):
        settings, llm = Settings(_env_file=None), llm or FakeLLM()
        return ChatService(settings, Retriever(settings, FakeEmbedder(), FakeStore(), llm), llm, tracer)

    return build


def text_of(events):
    return "".join(data["text"] for name, data in events if name == "token")


def test_a_streamed_question_is_recorded_with_all_its_steps(service, records):
    client, finished = records
    assert text_of(service(Tracer(client)).stream("who is steve", [], "chat-1")) == ANSWER
    steps = finished()
    assert set(steps) == {"chat", "topic-check", "embed-question", "search", "write-answer"}
    assert all(s["session.id"] == "chat-1" for s in steps.values())
    assert steps["chat"]["langfuse.observation.input"] == "who is steve" and steps["chat"]["langfuse.observation.output"] == ANSWER
    answer = steps["write-answer"]
    assert answer["langfuse.observation.model.name"] == "fake-model" and answer["langfuse.observation.output"] == ANSWER
    assert json.loads(answer["langfuse.observation.usage_details"]) == {"input": 100, "output": 9}
    assert "langfuse.observation.completion_start_time" in answer
    assert "Alpha-Tools" in steps["search"]["langfuse.observation.output"]


def test_the_steps_belong_to_one_trace(service):
    memory = InMemorySpanExporter()
    client = Langfuse(public_key=f"pk-test-{next(numbers)}", secret_key="sk", base_url="http://127.0.0.1:9", tracer_provider=TracerProvider(), span_exporter=memory)
    list(service(Tracer(client)).stream("who is steve", []))
    client.flush()
    spans = memory.get_finished_spans()
    root = next(s for s in spans if s.name == "chat")
    assert len({s.context.trace_id for s in spans}) == 1
    assert all(s.parent.span_id == root.context.span_id for s in spans if s is not root)


def test_a_ready_made_reply_is_recorded_too(service, records):
    client, finished = records
    reply = service(Tracer(client)).answer("what is 2 + 2", [])
    steps = finished()
    assert set(steps) == {"chat"} and steps["chat"]["langfuse.observation.output"] == reply["answer"]


def test_private_details_are_removed_before_sending(service, records):
    client, finished = records
    list(service(Tracer(client)).stream("who is steve? I am jo@example.com, +49 30 123 4567", [{"role": "user", "content": "mail me: old@example.com"}]))
    sent = json.dumps(finished())
    assert "jo@example.com" not in sent and "123 4567" not in sent and "old@example.com" not in sent and "[removed]" in sent


def test_a_failed_model_is_recorded_and_still_reported(service, records):
    client, finished = records
    with pytest.raises(LLMUnavailable):
        list(service(Tracer(client), FakeLLM(LLMUnavailable("down"))).stream("who is steve", []))
    steps = finished()
    assert steps["chat"]["langfuse.observation.level"] == steps["write-answer"]["langfuse.observation.level"] == "ERROR"


def test_a_visitor_who_leaves_early_still_closes_the_record(service, records):
    client, finished = records
    long = FakeLLM()
    long.stream = lambda messages, usage=None: iter(["Steve builds many useful things. " * 5] * 3)
    events = service(Tracer(client), long).stream("who is steve", [])
    next(events), next(events)  # the sources and the first words
    events.close()
    steps = finished()
    assert steps["chat"]["langfuse.observation.level"] == "WARNING" and "write-answer" in steps


class Broken:
    def __getattr__(self, _):
        raise RuntimeError("Langfuse is broken")


def test_a_broken_langfuse_never_changes_the_answer(service):
    tracer = Tracer(Broken(), flush=True)
    assert text_of(service(tracer).stream("who is steve", [])) == ANSWER
    assert service(tracer).answer("who is steve", [])["answer"] == ANSWER
    tracer.close()


def test_an_unreachable_langfuse_delays_the_end_only_briefly(service):
    settings = Settings(_env_file=None, langfuse_public_key=f"pk-test-{next(numbers)}", langfuse_secret_key="sk", langfuse_base_url="http://127.0.0.1:9")
    start = time.monotonic()
    assert text_of(service(build_tracer(settings, hosted=True)).stream("who is steve", [])) == ANSWER
    assert time.monotonic() - start < 10


def test_without_both_keys_nothing_is_recorded(service):
    for keys in ({}, {"langfuse_public_key": "pk"}, {"langfuse_secret_key": "sk"}):
        tracer = build_tracer(Settings(_env_file=None, **keys), hosted=False)
        assert tracer.start("hi") is NO_TRACE
    assert text_of(service(tracer).stream("who is steve", [])) == ANSWER


# ---------- token counts ----------

def test_cloudflare_token_counts_are_read():
    line = {"choices": [{"delta": {"content": "Hi"}}]}
    last = {"choices": [], "usage": {"prompt_tokens": 12, "completion_tokens": 3}}
    body = f"data: {json.dumps(line)}\n\ndata: {json.dumps(last)}\n\ndata: [DONE]\n\n"
    llm, usage = CloudflareLLM(Settings(_env_file=None), transport=httpx.MockTransport(lambda _: httpx.Response(200, text=body))), {}
    assert list(llm.stream([], usage=usage)) == ["Hi"] and usage == {"input": 12, "output": 3}


def test_ollama_token_counts_are_read():
    body = '{"message": {"content": "Hi"}}\n{"message": {"content": ""}, "done": true, "prompt_eval_count": 12, "eval_count": 3}\n'
    llm, usage = OllamaLLM(Settings(_env_file=None), transport=httpx.MockTransport(lambda _: httpx.Response(200, text=body))), {}
    assert list(llm.stream([], usage=usage)) == ["Hi"] and usage == {"input": 12, "output": 3}


# ---------- the API ----------

def test_the_page_is_told_when_questions_are_recorded(client, monkeypatch):
    assert client.get("/api/v1/profile").json()["questions_recorded"] is False
    monkeypatch.setattr(main, "get_settings", lambda: Settings(_env_file=None, langfuse_public_key="pk", langfuse_secret_key="sk"))
    assert client.get("/api/v1/profile").json()["questions_recorded"] is True


def test_the_conversation_id_is_optional_and_checked(client):
    ask = lambda **extra: client.post("/api/v1/chat", json={"message": "hi", **extra}).status_code  # noqa: E731
    assert ask() == 200 and ask(session_id="a1b2-c3") == 200
    assert ask(session_id="x" * 65) == 422 and ask(session_id="jo@example.com") == 422
