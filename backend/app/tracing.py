"""Optional records of how each question was answered, sent to Langfuse. Off unless both LANGFUSE keys are set.

One trace per question, with one step inside it for each model call and search. Rules:
- Recording never changes or breaks an answer: every call to Langfuse is guarded, and a failure only goes to the log.
- redact() runs on everything first, so e-mail addresses, phone numbers and secrets are never sent.
- Steps are started from their parent, never from a "current" one: a streamed answer moves between threads, where a
  current step would get lost."""

import logging
from collections.abc import Iterator
from datetime import UTC, datetime

from app.config import Settings
from app.safety import redact

log = logging.getLogger("app")
TIMEOUT = 5  # seconds Langfuse may take before a record is given up


def mask(*, data, **_):
    """Langfuse calls this on every input, output and metadata value before it is sent."""
    if isinstance(data, str):
        return redact(data)
    if isinstance(data, dict):
        return {key: mask(data=value) for key, value in data.items()}
    if isinstance(data, list | tuple):
        return [mask(data=value) for value in data]
    return data


class NoTrace:
    """Recording is off: the same methods as Trace, doing only the real work."""

    def __enter__(self):
        return self

    def __exit__(self, *_) -> None:
        pass

    def note(self, **fields) -> None:
        pass

    def say(self, text: str) -> None:
        pass

    def chat(self, name: str, llm, messages: list[dict], **options) -> str:
        return llm.chat(messages, **options)

    def stream(self, name: str, llm, messages: list[dict]) -> Iterator[str]:
        return llm.stream(messages)

    def embed(self, name: str, embedder, text: str) -> list[float]:
        return embedder.embed_query(text)

    def search(self, query: str, hits: list[dict]) -> None:
        pass


NO_TRACE = NoTrace()


class Trace(NoTrace):
    """The record of one question. Use it as a context manager: leaving it closes the record."""

    def __init__(self, client, question: str, session_id: str | None, flush: bool):
        self.client, self.flush, self.answer, self.metadata = client, flush, "", {}
        self.shared = {"trace_name": "chat", **({"session_id": session_id} if session_id else {})}
        self.root = self._start(client, name="chat", input=question)

    # ---------- guarded calls to Langfuse ----------

    def _start(self, parent, **fields):
        if parent is None:
            return None
        try:
            from langfuse import propagate_attributes

            with propagate_attributes(**self.shared):
                return parent.start_observation(**fields)
        except Exception as error:  # noqa: BLE001 - recording is a bonus, never a reason to fail
            log.warning("Langfuse: a step was not recorded (%s).", type(error).__name__)

    @staticmethod
    def _end(step, **fields) -> None:
        if step is None:
            return
        try:
            step.update(**fields)
            step.end()
        except Exception as error:  # noqa: BLE001
            log.warning("Langfuse: a step was not recorded (%s).", type(error).__name__)

    @staticmethod
    def _failure(error: BaseException) -> dict:
        if isinstance(error, GeneratorExit):
            return {"level": "WARNING", "status_message": "The visitor left before the answer was finished."}
        return {"level": "ERROR", "status_message": redact(f"{type(error).__name__}: {error}")}

    # ---------- the whole question ----------

    def __exit__(self, _type, error, _traceback) -> None:
        self._end(self.root, output=self.answer, metadata=self.metadata, **(self._failure(error) if error else {}))
        if self.flush:  # a serverless host may freeze as soon as the reply ends, so send now
            try:
                self.client.flush()
            except Exception as failure:  # noqa: BLE001
                log.warning("Langfuse: the record was not sent (%s).", type(failure).__name__)

    def note(self, **fields) -> None:
        self.metadata.update(fields)

    def say(self, text: str) -> None:
        """Add text the visitor was sent."""
        self.answer += text

    # ---------- its steps ----------

    def chat(self, name: str, llm, messages: list[dict], **options) -> str:
        usage: dict = {}
        step = self._start(self.root, name=name, as_type="generation", model=llm.model, input=messages)
        try:
            text = llm.chat(messages, usage=usage, **options)
        except Exception as error:
            self._end(step, **self._failure(error))
            raise
        self._end(step, output=text, usage_details=usage or None)
        return text

    def stream(self, name: str, llm, messages: list[dict]) -> Iterator[str]:
        usage: dict = {}
        text, first, failure = "", None, {}
        step = self._start(self.root, name=name, as_type="generation", model=llm.model, input=messages)
        try:
            for token in llm.stream(messages, usage=usage):
                first = first or datetime.now(UTC)
                text += token
                yield token
        except BaseException as error:  # GeneratorExit too: the visitor left, or the answer was stopped
            failure = {"level": "WARNING", "status_message": "Stopped early."} if isinstance(error, GeneratorExit) else self._failure(error)
            raise
        finally:
            self._end(step, output=text, completion_start_time=first, usage_details=usage or None, **failure)

    def embed(self, name: str, embedder, text: str) -> list[float]:
        step = self._start(self.root, name=name, as_type="embedding", model=embedder.model_name, input=text)
        try:
            vector = embedder.embed_query(text)
        except Exception as error:
            self._end(step, **self._failure(error))
            raise
        self._end(step, output=f"{len(vector)} numbers")
        return vector

    def search(self, query: str, hits: list[dict]) -> None:
        found = [{"repository": h["meta"].get("repo"), "type": h["meta"].get("doc_type"), "section": h["meta"].get("section"), "score": round(float(h["score"]), 3)} for h in hits]
        self._end(self._start(self.root, name="search", as_type="retriever", input=query), output=found)


class Tracer:
    """Starts a Trace for each question, or NO_TRACE when recording is off."""

    def __init__(self, client=None, flush: bool = False):
        self.client, self.flush = client, flush

    def start(self, question: str, session_id: str | None = None) -> NoTrace:
        return Trace(self.client, question, session_id, self.flush) if self.client else NO_TRACE

    def close(self) -> None:
        if self.client:
            try:
                self.client.shutdown()  # sends what is still waiting
            except Exception as error:  # noqa: BLE001
                log.warning("Langfuse: the last records were not sent (%s).", type(error).__name__)


def build_tracer(settings: Settings, hosted: bool) -> Tracer:
    if not settings.records_questions:
        return Tracer()
    try:
        from langfuse import Langfuse
        from opentelemetry.sdk.trace import TracerProvider

        client = Langfuse(
            public_key=settings.langfuse_public_key, secret_key=settings.langfuse_secret_key, base_url=settings.langfuse_base_url,
            environment="production" if hosted else "development", timeout=TIMEOUT, mask=mask,
            tracer_provider=TracerProvider(),  # its own, so other libraries' records (ChromaDB has some) never end up in it
        )  # fmt: skip
    except Exception as error:  # noqa: BLE001
        log.warning("Langfuse could not start (%s), so questions are not recorded.", type(error).__name__)
        return Tracer()
    return Tracer(client, flush=hosted)
