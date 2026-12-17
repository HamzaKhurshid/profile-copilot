# Profile Copilot

A chatbot that answers questions about one developer, using only their public GitHub data. Visitors ask things like "What has he built?" or "Does she use Python?" and get short, friendly, grounded answers with links to the repositories. Everything runs on your own machine.

```
GitHub  ->  fetch  ->  chunk  ->  embed  ->  ChromaDB + profile.json      (once, at setup)

question -> gates -> facts + vector search -> Qwen3 8B -> streamed answer   (every question)
```

## Requirements

- Python 3.11 or newer
- [Ollama](https://ollama.com) with the `qwen3:8b` model (setup offers to pull it)
- Node.js 20 or newer, for the web page

## Quick start

From the repository root:

```bash
python3 start.py
```

The first run asks for a GitHub username, your name, pronouns, LinkedIn (skipped if your GitHub profile lists it) and an optional GitHub token. It then installs the backend dependencies, fetches GitHub, builds the knowledge base, and starts the API (http://127.0.0.1:8000) and the web page (http://127.0.0.1:3000). Open the web page and ask a question. Ctrl+C stops both. Later runs skip the questions and the fetch and just start.

The token is saved to `backend/.env` with owner-only permissions. Create one at https://github.com/settings/tokens/new with no scopes: it only raises GitHub's limit from 60 to 5,000 requests an hour. The first run also downloads the embedding model (a few hundred MB) and, if missing, offers to pull `qwen3:8b` (about 5 GB).

## Commands

```bash
python3 start.py               # set up if needed, then start the API and the web page
python3 start.py --build-only  # fetch and index GitHub again (changed repositories only), start nothing
python3 start.py --reset       # delete everything in backend/data/ (asks first); keeps .env and the code
```

To switch to another GitHub account: `--reset`, then `python3 start.py` and answer the questions. The saved token is reused. One person is held at a time; a new account replaces the previous data.

### Running the two apps separately

The root `start.py` is a thin wrapper around `backend/start.py` and the web app in `web/`. To run them yourself:

```bash
# terminal 1: the API only
cd backend && python3 start.py

# terminal 2: the web page
cd web && npm install && npm run dev
```

If the API is not on port 8000, set `CHAT_API_URL` in `web/.env.local` (see `web/.env.example`) and restart the page. Use `127.0.0.1`, not `localhost`, to open the page.

## What is fetched

Public data only: profile, follower counts, organizations, the `username/username` profile README, and for the user's own repositories the metadata, languages, topics and default README. Forks, archived repositories, private repositories, source code, commits and issues are never fetched.

## How an answer is made

1. **Gates.** Cheap checks run first: regex rules for requests like "write a function", general-knowledge questions, negative or opinion questions, and personal ones (salary, email), then one tiny Qwen call that labels the question, including `off_topic`. Most refusals and redirects end here, in under a second, with fixed text.
2. **Facts.** Exact numbers, languages and skills come from `data/profile.json`, never from the model.
3. **Search.** The question is embedded with nomic and ChromaDB returns the nearest chunks (cosine similarity, HNSW index). Chunks containing a named technology or repository are added by exact match. Best chunks are selected within a 3,500-token budget.
4. **Answer.** Qwen3 8B (via Ollama) writes a short answer from the facts and chunks only, streamed to the page. With no evidence, the reply is a fixed one that points to the developer's contact links.

Tone: positive about the developer, concise, never inventing skills, years of experience or popularity, and never listing weaknesses. Technology claims carry an evidence level: `mentioned`, `declared` or `described_as_used`.

## Data (`backend/data/`, gitignored)

| File | Holds |
|---|---|
| `settings.json` | the setup answers (username, name, pronouns, LinkedIn) |
| `profile.json` | everything fetched, plus skills with evidence levels; the web page reads it directly |
| `chroma/` | README and summary chunks with 768-number nomic vectors (ChromaDB) |

`backend/.env` holds the optional token and settings such as the model, ports and CORS origin; see `backend/.env.example`.

## API (`/api/v1`)

- `POST /chat` with `{message, history: [{role, content}]}` returns `{answer, sources, query_type}`
- `POST /chat/stream` takes the same request and replies with Server-Sent Events: `sources`, `token`, `done`, `error`
- `GET /health` reports the profile, vector store, embeddings and model

Chat history is kept in the browser and sent with each request. There are no GitHub, sync or admin endpoints: fetching happens only through `start.py`. The server binds to 127.0.0.1 and only allows the web page's origin.

## Project layout

```
start.py                     run everything from the root (wraps backend/start.py --web)
backend/                     Python, FastAPI
  start.py                   questions, venv, fetch, start the API; --web, --build-only, --reset
  requirements.txt, .env.example
  app/
    main.py                  FastAPI routes: /chat, /chat/stream, /health
    chat.py                  builds the prompt, fixed replies, streaming
    retrieval.py             gates, query types, facts, vector + exact-name search, selection
    pipeline.py, refresh.py  fetch -> evidence -> chunk -> embed -> store (incremental)
    embeddings.py            nomic-embed-text-v1.5 via sentence-transformers
    vectors.py               ChromaDB wrapper
    llm.py                   Ollama client (chat and streaming)
    config.py                settings and paths
    github/                  client.py (GitHub REST, retries), fetch.py (profile, repos, READMEs)
    knowledge/               markdown.py, chunker.py, extractor.py, technologies.py,
                             documents.py (summaries), store.py (profile.json)
    prompts/assistant.txt    the system prompt
web/                         Next.js 16 + React 19 (Aurora dark theme)
  .env.example               CHAT_API_URL, PROFILE_FILE (both optional)
  app/                       page, layout, styles, /api/chat and /api/chat/stream proxies
  components/                chat.tsx (streaming chat), answer-text.tsx (safe rendering)
  lib/profile.ts             reads backend/data/profile.json
```

## Stack

| Job | Tool |
|---|---|
| API | FastAPI + uvicorn + pydantic |
| GitHub | httpx (REST API) |
| Markdown parsing | markdown-it-py |
| Chunking | own code: heading-aware, about 500 tokens (min 300, max 800), 40-token overlap, header on every chunk |
| Embeddings | sentence-transformers with `nomic-embed-text-v1.5` (needs `transformers<5`) |
| Vector database | ChromaDB, persistent, cosine |
| Language model | Qwen3 8B through Ollama, temperature 0.2 |
| Web | Next.js, React, TypeScript |

## Notes and limits

- Everything stays on your machine. The only outside calls are to GitHub (setup) and to Hugging Face (first download of the embedding model).

- The rule-based gates are English only, and the Qwen label can occasionally vary, so an unusual off-topic question may get through.
- Full answers take roughly 4 to 30 seconds on a laptop with the 8B model; streaming makes the wait readable.
- There are no automated tests or metrics yet.
