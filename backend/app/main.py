"""The API: chat (plain and streaming), the public profile, and health. GitHub fetching is never reachable
from here: it only happens through start.py."""

import json
import logging
import threading
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field

from app.chat import ChatService, NotReady
from app.config import PROFILE_FILE, get_settings
from app.embeddings import Embedder
from app.knowledge.store import read_profile
from app.llm import LLMUnavailable, OllamaLLM
from app.public import public_profile
from app.retrieval import Retriever
from app.vectors import VectorStore

log = logging.getLogger("app")


class Turn(BaseModel):
    role: str
    content: str = Field(max_length=4000)


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    history: list[Turn] = []  # the browser keeps the conversation and sends it back


def error(status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse({"error": {"code": code, "message": message}}, status_code=status)


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    embedder = Embedder(settings.embedding_model, settings.embedding_batch_size)
    llm = OllamaLLM(settings)
    store = VectorStore()
    app.state.embedder, app.state.llm, app.state.store = embedder, llm, store
    app.state.chat = ChatService(settings, Retriever(settings, embedder, store, llm), llm)
    threading.Thread(target=lambda: embedder.dimension, daemon=True).start()  # load the model while the server starts
    yield


app = FastAPI(title="Personal AI Portfolio Assistant", version="1.0.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=get_settings().cors_list, allow_methods=["GET", "POST"], allow_headers=["Content-Type"])


@app.exception_handler(RequestValidationError)
async def invalid(_: Request, exc: RequestValidationError):
    return error(422, "invalid_request", "; ".join(f"{'.'.join(map(str, e['loc'][1:]))}: {e['msg']}" for e in exc.errors()))


@app.post("/api/v1/chat")
def chat(body: ChatRequest, request: Request):
    try:
        return request.app.state.chat.answer(body.message, [t.model_dump() for t in body.history])
    except NotReady as e:
        return error(503, "not_ready", str(e))
    except LLMUnavailable as e:
        return error(503, "llm_unavailable", str(e))


@app.post("/api/v1/chat/stream")
def chat_stream(body: ChatRequest, request: Request):
    service: ChatService = request.app.state.chat
    history = [t.model_dump() for t in body.history]

    def events():
        try:
            for name, data in service.stream(body.message, history):
                yield f"event: {name}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"
        except NotReady as e:
            yield f"event: error\ndata: {json.dumps({'code': 'not_ready', 'message': str(e)})}\n\n"
        except LLMUnavailable as e:
            yield f"event: error\ndata: {json.dumps({'code': 'llm_unavailable', 'message': str(e)})}\n\n"

    return StreamingResponse(events(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.get("/api/v1/profile")
def profile():
    """Who the assistant is about, for the web page's headings and contact link. Only public fields."""
    return public_profile(read_profile())


@app.get("/api/v1/health")
def health(request: Request):
    profile = read_profile()
    llm = request.app.state.llm.health()
    store = request.app.state.store
    checks = {
        "profile": {"status": "ok" if profile else "missing", "file": PROFILE_FILE.name, "last_refreshed_at": (profile or {}).get("last_refreshed_at")},
        "vector_store": {"status": "ok" if store.count() else "empty", "chunks": store.count()},
        "embeddings": {"status": "ok", "model": get_settings().embedding_model},
        "llm": llm,
    }
    ready = checks["profile"]["status"] == "ok" and checks["vector_store"]["status"] == "ok" and llm["status"] == "ok"
    return {"status": "ok" if ready else "degraded", "checks": checks}
