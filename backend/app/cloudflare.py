"""The hosted alternative to Ollama and the local embedding model: Cloudflare Workers AI, over plain HTTPS.
Used only when AI_PROVIDER=cloudflare. Same methods as OllamaLLM and Embedder, so nothing else has to know."""

import json
import time
from collections.abc import Iterator

import httpx

from app.config import Settings
from app.llm import AllowanceUsed, LLMUnavailable

RETRY_AFTER = 0.7  # seconds to wait before the single retry of a busy or failed call
QUERY_PREFIX = "Instruct: Given a question about a software developer, retrieve passages that answer it\nQuery: "
PREPROCESSING_VERSION = "qwen3-query-v1"
BATCH = 16


class _Client:
    def __init__(self, settings: Settings, transport: httpx.BaseTransport | None = None):
        self.settings = settings
        self.http = httpx.Client(
            base_url=f"https://api.cloudflare.com/client/v4/accounts/{settings.cloudflare_account_id}/ai/v1",
            headers={"Authorization": f"Bearer {settings.cloudflare_api_token}"},
            timeout=httpx.Timeout(settings.cloudflare_timeout, connect=5.0), transport=transport)  # fmt: skip

    @staticmethod
    def _problem(status: int, body: str) -> LLMUnavailable:
        if status == 429 and ("daily free allocation" in body.lower() or '"code":4006' in body.replace(" ", "") or '"code":3036' in body.replace(" ", "")):
            return AllowanceUsed("Cloudflare's free daily allowance is used up. It resets at 00:00 UTC.")
        return LLMUnavailable(f"Cloudflare answered with status {status}: {body[:200]}")

    def open(self, path: str, body: dict) -> httpx.Response:
        """Send a request and return the open response once it is a good one. A busy or failed call is tried once more."""
        for last in (False, True):
            try:
                response = self.http.send(self.http.build_request("POST", path, json=body), stream=True)
                if response.status_code == 200:
                    return response
                response.read()
                response.close()
                problem = self._problem(response.status_code, response.text)
                retry = response.status_code in (408, 429) or response.status_code >= 500
            except httpx.HTTPError as error:
                problem, retry = LLMUnavailable(f"Cloudflare could not be reached ({type(error).__name__})."), True
            if last or not retry or isinstance(problem, AllowanceUsed):
                raise problem
            time.sleep(RETRY_AFTER)
        raise AssertionError("unreachable")

    def post(self, path: str, body: dict) -> dict:
        response = self.open(path, body)
        try:
            response.read()
            return response.json()
        except (httpx.HTTPError, ValueError) as error:
            raise LLMUnavailable(f"Cloudflare sent an unreadable reply ({type(error).__name__}).") from error
        finally:
            response.close()


class CloudflareLLM:
    def __init__(self, settings: Settings, transport: httpx.BaseTransport | None = None):
        self.settings, self.client = settings, _Client(settings, transport)

    @property
    def model(self) -> str:
        return self.settings.cloudflare_model

    @staticmethod
    def _count(reply: dict, usage: dict | None) -> None:
        """Put the token counts of a reply into `usage`, when the caller asked for them."""
        if usage is not None and (counts := reply.get("usage")):
            usage.update(input=counts.get("prompt_tokens") or 0, output=counts.get("completion_tokens") or 0)

    def _payload(self, messages: list[dict], stream: bool, max_tokens: int | None = None) -> dict:
        s = self.settings
        return {
            "model": s.cloudflare_model, "messages": messages, "stream": stream, "temperature": s.ollama_temperature, "max_tokens": max_tokens or s.ollama_max_tokens,
            "chat_template_kwargs": {"enable_thinking": False},  # thinking would use up the 8 tokens of the off-topic check and leave no label
        }  # fmt: skip

    def chat(self, messages: list[dict], max_tokens: int | None = None, usage: dict | None = None) -> str:
        reply = self.client.post("/chat/completions", self._payload(messages, False, max_tokens))
        try:
            text = (reply["choices"][0]["message"]["content"] or "").strip()
        except (KeyError, IndexError, TypeError) as error:
            raise LLMUnavailable("Cloudflare sent a reply without an answer.") from error
        self._count(reply, usage)
        if not text:
            raise LLMUnavailable("Cloudflare sent an empty answer.")
        return text

    def stream(self, messages: list[dict], usage: dict | None = None) -> Iterator[str]:
        response = self.client.open("/chat/completions", self._payload(messages, True))
        sent = False
        try:
            for line in response.iter_lines():
                if not line.startswith("data:"):
                    continue
                data = line[5:].strip()
                if data == "[DONE]":
                    break
                part = json.loads(data)
                if part.get("error") or part.get("errors"):
                    raise LLMUnavailable("Cloudflare stopped in the middle of an answer.")
                self._count(part, usage)
                choices = part.get("choices") or [{}]
                if token := (choices[0].get("delta") or {}).get("content"):
                    sent = True
                    yield token
        except (httpx.HTTPError, ValueError) as error:
            raise LLMUnavailable(f"Cloudflare stopped answering ({type(error).__name__}).") from error
        finally:
            response.close()
        if not sent:
            raise LLMUnavailable("Cloudflare sent an empty answer.")

    def warm_up(self) -> None:
        """Nothing to load, and a call would use up part of the daily allowance."""

    def health(self) -> dict:
        """Only checks the settings: a real call would spend the allowance on every health check."""
        ready = bool(self.settings.cloudflare_account_id and self.settings.cloudflare_api_token)
        return {"status": "ok" if ready else "unavailable", "model": self.settings.cloudflare_model, **({} if ready else {"detail": "CLOUDFLARE_ACCOUNT_ID or CLOUDFLARE_API_TOKEN is missing"})}


class CloudflareEmbedder:
    def __init__(self, settings: Settings, transport: httpx.BaseTransport | None = None):
        self.model_name, self.client = settings.cloudflare_embedding_model, _Client(settings, transport)

    @property
    def fingerprint(self) -> str:
        return f"{self.model_name}|{PREPROCESSING_VERSION}"

    def _encode(self, texts: list[str]) -> list[list[float]]:
        reply = self.client.post("/embeddings", {"model": self.model_name, "input": texts})
        try:
            vectors = [item["embedding"] for item in sorted(reply["data"], key=lambda item: item["index"])]
        except (KeyError, TypeError) as error:
            raise LLMUnavailable("Cloudflare sent a reply without embeddings.") from error
        if len(vectors) != len(texts):
            raise LLMUnavailable("Cloudflare sent the wrong number of embeddings.")
        return vectors

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [v for start in range(0, len(texts), BATCH) for v in self._encode(texts[start : start + BATCH])]

    def embed_query(self, text: str) -> list[float]:
        return self._encode([QUERY_PREFIX + text])[0]
