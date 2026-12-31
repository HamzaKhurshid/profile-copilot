"""Qwen3 through Ollama's chat API."""

import json
from collections.abc import Iterator

import httpx

from app.config import Settings


class LLMUnavailable(Exception):
    pass


class AllowanceUsed(LLMUnavailable):
    """The hosted model's free daily allowance is used up: asking again today will not help."""


class OllamaLLM:
    def __init__(self, settings: Settings, transport: httpx.BaseTransport | None = None):
        self.settings = settings
        self.http = httpx.Client(base_url=settings.ollama_base_url, timeout=httpx.Timeout(settings.ollama_timeout, connect=5.0), transport=transport)

    @property
    def model(self) -> str:
        return self.settings.ollama_model

    @staticmethod
    def _count(reply: dict, usage: dict | None) -> None:
        """Put the token counts of a reply into `usage`, when the caller asked for them."""
        if usage is not None and "eval_count" in reply:
            usage.update(input=reply.get("prompt_eval_count", 0), output=reply["eval_count"])

    def _payload(self, messages: list[dict], stream: bool, max_tokens: int | None = None) -> dict:
        s = self.settings
        return {
            "model": s.ollama_model, "messages": messages, "stream": stream, "think": False,  # thinking mode off: faster, cleaner answers
            "keep_alive": s.ollama_keep_alive,  # stay loaded between visitors, so the next question does not wait for the model to load
            "options": {"temperature": s.ollama_temperature, "num_ctx": s.ollama_num_ctx, "num_predict": max_tokens or s.ollama_max_tokens},
        }  # fmt: skip

    def chat(self, messages: list[dict], max_tokens: int | None = None, usage: dict | None = None) -> str:
        try:
            response = self.http.post("/api/chat", json=self._payload(messages, False, max_tokens))
            response.raise_for_status()
            reply = response.json()
            self._count(reply, usage)
            return reply["message"]["content"].strip()
        except (httpx.HTTPError, KeyError, ValueError) as error:
            raise LLMUnavailable(f"Ollama could not answer ({type(error).__name__}). Is it running with `{self.settings.ollama_model}` pulled?") from error

    def stream(self, messages: list[dict], usage: dict | None = None) -> Iterator[str]:
        try:
            with self.http.stream("POST", "/api/chat", json=self._payload(messages, True)) as response:
                response.raise_for_status()
                for line in response.iter_lines():
                    if not line:
                        continue
                    part = json.loads(line)
                    if token := part.get("message", {}).get("content"):
                        yield token
                    if part.get("done"):
                        self._count(part, usage)
                        return
        except (httpx.HTTPError, ValueError) as error:
            raise LLMUnavailable(f"Ollama stopped answering ({type(error).__name__}).") from error

    def warm_up(self) -> None:
        """Load the model into memory now (same settings as real calls, so Ollama does not reload it). Never raises."""
        try:
            self.chat([{"role": "user", "content": "hi"}], max_tokens=1)
        except LLMUnavailable:
            pass  # Ollama is not up yet: the first real question will load the model

    def health(self) -> dict:
        try:
            names = [m["name"] for m in self.http.get("/api/tags", timeout=3.0).json().get("models", [])]
        except (httpx.HTTPError, ValueError):
            return {"status": "unavailable", "detail": "Ollama is not reachable", "model": self.settings.ollama_model}
        wanted = self.settings.ollama_model
        present = wanted in names or any(n.split(":")[0] == wanted and ":" not in wanted for n in names)
        return {"status": "ok" if present else "model_missing", "model": wanted, **({} if present else {"detail": f"run: ollama pull {wanted}"})}
