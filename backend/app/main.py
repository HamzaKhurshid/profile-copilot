"""The API: chat (plain and streaming), the public profile, and health. GitHub fetching is never reachable
from here: it only happens through start.py."""

import hmac
import json
import logging
import threading
import time
from collections import deque
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field

from app.chat import ChatService, NotReady
from app.config import get_settings, is_hosted
from app.knowledge.store import INDEX_SCHEMA, read_profile
from app.llm import LLMUnavailable
from app.providers import build
from app.public import public_profile
from app.retrieval import Retriever
from app.tracing import build_tracer

log = logging.getLogger("app")


class Turn(BaseModel):
    role: str
    content: str = Field(max_length=4000)


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    history: list[Turn] = Field(default=[], max_length=40)  # the browser keeps the conversation and sends it back
    session_id: str | None = Field(default=None, max_length=64, pattern=r"^[A-Za-z0-9-]+$")  # random, one per conversation; only used to group records


UNAVAILABLE = "The assistant is unavailable right now."  # the only thing a visitor is ever told about a failure


def error(status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse({"error": {"code": code, "message": message}}, status_code=status)


def public_sources(sources: list[dict]) -> list[dict]:
    """Only what a visitor needs to open a repository. Internal labels (document type, section, query type) stay inside."""
    return [{"name": s.get("repository") or ("LinkedIn profile" if s.get("source") == "linkedin" else "GitHub profile"), "url": s.get("url")} for s in sources]


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    embedder, llm, store = build(settings)
    tracer = build_tracer(settings, is_hosted())
    app.state.embedder, app.state.llm, app.state.store = embedder, llm, store
    app.state.chat = ChatService(settings, Retriever(settings, embedder, store, llm), llm, tracer)
    if settings.ai_provider == "cloudflare":  # nothing to load into memory
        yield
        tracer.close()
        return
    threading.Thread(target=lambda: embedder.dimension, daemon=True).start()  # load the embedding model while the server starts
    threading.Thread(target=llm.warm_up, daemon=True).start()  # and the language model, so the first visitor does not wait
    yield
    tracer.close()


_docs = get_settings().enable_docs
app = FastAPI(title="Personal AI Portfolio Assistant", version="1.0.0", lifespan=lifespan,
              docs_url="/docs" if _docs else None, redoc_url="/redoc" if _docs else None, openapi_url="/openapi.json" if _docs else None)  # fmt: skip
app.add_middleware(CORSMiddleware, allow_origins=get_settings().cors_list, allow_methods=["GET", "POST"], allow_headers=["Content-Type"])


@app.exception_handler(RequestValidationError)
async def invalid(_: Request, exc: RequestValidationError):
    log.info("Rejected request: %s", "; ".join(f"{'.'.join(map(str, e['loc'][1:]))}: {e['msg']}" for e in exc.errors()))
    return error(422, "invalid_request", "That message could not be read. Keep it between 1 and 2,000 characters.")


def refused(request: Request) -> JSONResponse | None:
    """With CHAT_API_KEY set, only the web page may ask. A hosted copy without a key refuses everyone: its address is
    public, and open questions there would spend the daily allowance."""
    key = get_settings().chat_api_key
    if not key and not is_hosted():
        return None
    if key and hmac.compare_digest(request.headers.get("x-api-key", "").encode(), key.encode()):
        return None
    if not key:
        log.error("CHAT_API_KEY is not set, so every question is refused.")
    return error(403, "forbidden", "Not allowed.")


_rate_lock = threading.Lock()


def too_many(request: Request) -> JSONResponse | None:
    """One limit for all visitors together: the web page forwards every question, so the API cannot tell them apart.
    It keeps a public deployment from queueing unlimited work for the model."""
    limit = get_settings().rate_limit_per_minute
    if limit <= 0:
        return None
    with _rate_lock:
        if not hasattr(request.app.state, "asked"):
            request.app.state.asked = deque()
        asked, now = request.app.state.asked, time.monotonic()
        while asked and now - asked[0] >= 60:
            asked.popleft()
        if len(asked) >= limit:
            return error(429, "too_many_requests", "Too many questions right now. Please try again in a minute.")
        asked.append(now)
    return None


@app.post("/api/v1/chat")
def chat(body: ChatRequest, request: Request):
    if denied := refused(request):
        return denied
    if limited := too_many(request):
        return limited
    try:
        result = request.app.state.chat.answer(body.message, [t.model_dump() for t in body.history], body.session_id)
    except (NotReady, LLMUnavailable) as e:
        log.warning("Chat unavailable: %s", e)  # the reason is for the operator's log, not for the visitor
        return error(503, "unavailable", UNAVAILABLE)
    return {"answer": result["answer"], "sources": public_sources(result["sources"])}


@app.post("/api/v1/chat/stream")
def chat_stream(body: ChatRequest, request: Request):
    if denied := refused(request):
        return denied
    if limited := too_many(request):
        return limited
    service: ChatService = request.app.state.chat
    history = [t.model_dump() for t in body.history]

    def events():
        try:
            for name, data in service.stream(body.message, history, body.session_id):
                if name == "sources":
                    data = {"sources": public_sources(data["sources"])}
                yield f"event: {name}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"
        except (NotReady, LLMUnavailable) as e:
            log.warning("Chat unavailable: %s", e)
            yield f"event: error\ndata: {json.dumps({'code': 'unavailable', 'message': UNAVAILABLE})}\n\n"

    return StreamingResponse(events(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.get("/api/v1/profile")
def profile(request: Request):
    """Who the assistant is about, for the web page's headings and contact link. Only public fields."""
    if denied := refused(request):
        return denied
    return {**public_profile(read_profile()), "questions_recorded": get_settings().records_questions}


@app.get("/api/v1/health")
def health(request: Request):
    """Only ok or degraded. What exactly is wrong (models, index, files) goes to the log, never to the caller."""
    profile = read_profile()
    llm = request.app.state.llm.health()
    store = request.app.state.store
    problems = []
    if not profile:
        problems.append("profile.json is missing")
    if not store.count():
        problems.append("the vector index is empty")
    if profile and (profile.get("embedding") or {}).get("schema") != INDEX_SCHEMA:
        problems.append("the index is from an older version: run python3 start.py --build-only")
    if llm["status"] != "ok":
        problems.append(f"language model: {llm.get('detail') or llm['status']}")
    if problems:
        log.warning("Health check degraded: %s", "; ".join(problems))
    return {"status": "degraded" if problems else "ok"}
