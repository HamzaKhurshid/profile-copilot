import json

import httpx

from app.config import Settings
from app.llm import OllamaLLM


def llm_with(handler):
    return OllamaLLM(Settings(), transport=httpx.MockTransport(handler))


def test_every_call_asks_ollama_to_keep_the_model_loaded():
    seen = []

    def handler(request):
        seen.append(json.loads(request.content))
        return httpx.Response(200, json={"message": {"content": "ok"}})

    llm_with(handler).chat([{"role": "user", "content": "hi"}])
    assert seen[0]["keep_alive"] == "30m"


def test_warm_up_sends_one_tiny_call_with_the_real_context_size():
    seen = []

    def handler(request):
        seen.append(json.loads(request.content))
        return httpx.Response(200, json={"message": {"content": "h"}})

    llm_with(handler).warm_up()
    assert len(seen) == 1 and seen[0]["options"]["num_predict"] == 1 and seen[0]["options"]["num_ctx"] == Settings().ollama_num_ctx


def test_warm_up_never_raises_when_ollama_is_down():
    def handler(request):
        raise httpx.ConnectError("down")

    llm_with(handler).warm_up()  # must not raise
