# 🤖 Profile Copilot

**A RAG-based AI assistant that answers questions about your work**, using your public GitHub data and, optionally, your LinkedIn profile. Visitors ask "What has she built?" or "Does he use Python?" and get short answers with links. Run it **on your own computer** with no AI service, API key or per-question fee, or put it **online for free** so it works while your computer is off.

[![Try it live](https://img.shields.io/badge/Try_it_live-hamza--copilot.vercel.app-000000?style=for-the-badge&logo=vercel&logoColor=white)](https://hamza-copilot.vercel.app)

## 🎬 Demo

[![Demo of Profile Copilot: setup in a terminal, then visitors asking about projects, skills and work history](media/demo.gif)](https://cdn.jsdelivr.net/gh/HamzaKhurshid/profile-copilot@619aa61/media/demo.mp4)

**🔊 [Watch with sound](https://cdn.jsdelivr.net/gh/HamzaKhurshid/profile-copilot@619aa61/media/demo.mp4)** (36 seconds). The person in the demo, John Doe, and his details are made up.

## ✨ What it does

- 💬 Answers about projects, skills, experience and contact links, and says which source each fact came from
- 🔒 Keeps your e-mail and phone private unless you choose to share them
- 🛡️ Refuses off-topic questions, and filters secrets and other people's contact details
- ⚡ Streams answers to a web page you can run for yourself or host
- 🕒 Knows which project is the latest from GitHub's dates, never from the model's guess
- 🌍 Runs in two ways from the same code: fully local (Qwen3 8B, ChromaDB) or hosted for free (Gemma 4 26B, Vercel + Cloudflare)
- 🧱 Hosted version: API locked with a shared key, a question limit per visitor, browser security headers, and a polite "come back tomorrow" when the free daily allowance is used up
- 📈 Optional: records how each question was answered in Langfuse, with private details removed, and tells visitors so

## 🚀 Quick start: run it locally

**You need** macOS or Linux (Windows is not supported), about 10 GB of free disk space, and:

| | Version | macOS ([Homebrew](https://brew.sh)) | Linux |
|---|---|---|---|
| ![Python](https://img.shields.io/badge/Python-3776AB?style=flat-square&logo=python&logoColor=white) | 3.12 or newer | `brew install python@3.12` | your package manager, with the `venv` package |
| ![Node.js](https://img.shields.io/badge/Node.js-5FA04E?style=flat-square&logo=nodedotjs&logoColor=white) | 20.9 or newer | `brew install node` | [nodejs.org](https://nodejs.org/en/download) |
| ![Ollama](https://img.shields.io/badge/Ollama-000000?style=flat-square&logo=ollama&logoColor=white) | any recent | [ollama.com/download](https://ollama.com/download) | [ollama.com/download](https://ollama.com/download) |

**1. Start Ollama** (open the app, or run `ollama serve`) and download the model, about 5 GB:

```bash
ollama pull qwen3:8b
```

**2. Get the code and start it:**

```bash
git clone https://github.com/HamzaKhurshid/profile-copilot.git
cd profile-copilot
python3 start.py
```

**3. Answer the setup questions.** Only your GitHub username is required; press Enter to accept the rest. The first run then installs everything and downloads the search model (a few hundred MB), which takes several minutes.

**4. Open http://127.0.0.1:3000** and ask something. Ctrl+C in the terminal stops everything. Next time, `python3 start.py` starts in seconds.

No account, key or `.env` file is needed. If your default `python3` is older, `start.py` looks for Python 3.12 or 3.13 by itself.

| Command | What it does |
|---|---|
| `python3 start.py` | set up if needed, then start |
| `python3 start.py --prod` | start with a production web build |
| `python3 start.py --build-only` | refresh the data from GitHub |
| `python3 start.py --linkedin-pdf /path/Profile.pdf` | add your LinkedIn career details (LinkedIn: **More > Save to PDF**) |
| `python3 start.py --reset` | delete the data and start over |

<details>
<summary><b>🩹 Something went wrong?</b></summary>
<br>

| What you see | What to do |
|---|---|
| `Ollama is not running` | open the Ollama app or run `ollama serve`, then start again |
| `This project needs Python 3.12` | install it (see the table above) and start again |
| `The web page needs ... Node.js` | install Node.js 20.9 or newer and start again |
| `address already in use` | the app is already running, or another program uses port 3000 or 8000: stop it first. The API's port can be changed with `APP_PORT` in `backend/.env` |
| `GitHub rate limit reached` | without a token GitHub allows 60 requests an hour, enough for about 25 repositories. Wait for the time shown, or add `GITHUB_TOKEN=...` to `backend/.env`, then run `python3 start.py` again: it continues where it stopped |
| Your newest project is missing | the data is a snapshot: refresh it with `python3 start.py --build-only` |
| The first answer is slow | the model is loading into memory; later answers are faster |

</details>

> ⚠️ **Before putting it on the internet:** follow "Put it online for free" under [Details](#-details), or put your own proxy with HTTPS and per-visitor limits in front. There is no login, and the built-in limit of 30 questions a minute is shared by all visitors. The privacy filters are pattern-based, a safety net and not a guarantee.

## 🧰 Tech stack

| | |
|---|---|
| 🖥️ **Frontend** | ![TypeScript](https://img.shields.io/badge/TypeScript-3178C6?style=flat-square&logo=typescript&logoColor=white) ![Next.js 16](https://img.shields.io/badge/Next.js_16-000000?style=flat-square&logo=nextdotjs&logoColor=white) ![React 19](https://img.shields.io/badge/React_19-20232A?style=flat-square&logo=react&logoColor=white) ![CSS](https://img.shields.io/badge/CSS-663399?style=flat-square&logo=css&logoColor=white) ![Node.js 20+](https://img.shields.io/badge/Node.js_20%2B-5FA04E?style=flat-square&logo=nodedotjs&logoColor=white) |
| ⚙️ **Backend** | ![Python 3.12+](https://img.shields.io/badge/Python_3.12%2B-3776AB?style=flat-square&logo=python&logoColor=white) ![FastAPI](https://img.shields.io/badge/FastAPI-009688?style=flat-square&logo=fastapi&logoColor=white) ![Uvicorn 🦄](https://img.shields.io/badge/Uvicorn_🦄-2C5F8A?style=flat-square) ![Pydantic](https://img.shields.io/badge/Pydantic-E92063?style=flat-square&logo=pydantic&logoColor=white) ![HTTPX 🌐](https://img.shields.io/badge/HTTPX_🌐-0B7285?style=flat-square) |
| 🧠 **LLM, local** | ![Ollama](https://img.shields.io/badge/Ollama-000000?style=flat-square&logo=ollama&logoColor=white) ![Qwen3 8B](https://img.shields.io/badge/Qwen3_8B-615CED?style=flat-square&logo=qwen&logoColor=white) |
| ☁️ **LLM, online** | ![Cloudflare Workers AI](https://img.shields.io/badge/Cloudflare_Workers_AI-F38020?style=flat-square&logo=cloudflare&logoColor=white) ![Gemma 4 26B](https://img.shields.io/badge/Gemma_4_26B-4285F4?style=flat-square&logo=googlegemini&logoColor=white) |
| 🔎 **Search (RAG), local** | ![ChromaDB 🗄️](https://img.shields.io/badge/ChromaDB_🗄️-FF6B35?style=flat-square) ![nomic-embed-text v1.5 🧬](https://img.shields.io/badge/nomic--embed--text_v1.5_🧬-4B32C3?style=flat-square) ![Sentence Transformers](https://img.shields.io/badge/Sentence_Transformers-FFB000?style=flat-square&logo=huggingface&logoColor=white) ![Transformers](https://img.shields.io/badge/Transformers-FF9D00?style=flat-square&logo=huggingface&logoColor=white) ![NumPy](https://img.shields.io/badge/NumPy-013243?style=flat-square&logo=numpy&logoColor=white) |
| 🔭 **Search (RAG), online** | ![Qwen3 Embedding 0.6B](https://img.shields.io/badge/Qwen3_Embedding_0.6B-615CED?style=flat-square&logo=qwen&logoColor=white) ![NumPy in-memory index](https://img.shields.io/badge/NumPy_in--memory_index-013243?style=flat-square&logo=numpy&logoColor=white) |
| 🌍 **Hosting** | ![Vercel](https://img.shields.io/badge/Vercel-000000?style=flat-square&logo=vercel&logoColor=white) ![Cloudflare](https://img.shields.io/badge/Cloudflare-F38020?style=flat-square&logo=cloudflare&logoColor=white) |
| 🛡️ **Protection** | ![Vercel Firewall rate limit](https://img.shields.io/badge/Vercel_Firewall-rate_limit-000000?style=flat-square&logo=vercel&logoColor=white) ![Content Security Policy](https://img.shields.io/badge/Content_Security_Policy_🔐-1F6FEB?style=flat-square) ![API key](https://img.shields.io/badge/Shared_API_key_🔑-2C5F8A?style=flat-square) |
| 📄 **Data sources** | ![GitHub REST API](https://img.shields.io/badge/GitHub_REST_API-181717?style=flat-square&logo=github&logoColor=white) ![LinkedIn PDF 💼](https://img.shields.io/badge/LinkedIn_PDF_💼-0A66C2?style=flat-square) ![pypdf 📑](https://img.shields.io/badge/pypdf_📑-B22222?style=flat-square) ![markdown-it-py](https://img.shields.io/badge/markdown--it--py-000000?style=flat-square&logo=markdown&logoColor=white) |
| 📈 **Monitoring, optional** | ![Langfuse](https://img.shields.io/badge/Langfuse-0A60B5?style=flat-square) |
| 🚀 **Run and test** | ![Docker Compose](https://img.shields.io/badge/Docker_Compose-2496ED?style=flat-square&logo=docker&logoColor=white) ![pytest](https://img.shields.io/badge/pytest-0A9EDC?style=flat-square&logo=pytest&logoColor=white) |

## 🎯 Skills

`Retrieval-augmented generation` `Local LLM integration` `Prompt design` `Vector search` `Document chunking` `REST API design` `Server-Sent Events` `PDF parsing` `Data redaction` `Prompt-injection defence` `Full-stack web` `Automated testing` `Docker` `Cloud deployment` `Serverless APIs` `Hosted LLM integration` `Rate limiting` `Web security headers` `LLM observability`

## ⚙️ How it works

![Animated diagram: a question goes from the web page to the API, then to search and the language model, and the answer streams back. Locally this uses nomic, ChromaDB and Qwen3 8B; online it uses Qwen3 Embedding and Gemma 4 26B on Cloudflare.](media/how-it-works.svg)

```
once, at setup          GitHub + LinkedIn PDF → chunk → embed → ChromaDB + profile.json
every question, local   checks → exact facts + ChromaDB search → Qwen3 8B → streamed answer
every question, online  checks → exact facts + in-memory search → Gemma 4 26B → streamed answer
```

| | 💻 Local (default) | 🌍 Online |
|---|---|---|
| Switch | `AI_PROVIDER=ollama` | `AI_PROVIDER=cloudflare` |
| Answers | Qwen3 8B through Ollama | Gemma 4 26B on Cloudflare Workers AI |
| Search model | nomic-embed-text v1.5 | Qwen3 Embedding 0.6B on Cloudflare Workers AI |
| Search index | ChromaDB | one JSON file, loaded into memory |
| Runs on | your computer | Vercel, as two projects |
| Your computer must stay on | yes | no |

### 🤔 Why two different models?

It is a deliberate choice: each version uses the model that fits the place it runs.

- **💻 Local: Qwen3 8B, because it has to fit on a personal computer.** It is a download of about 5 GB and needs no account, no key and no payment. There is no daily limit, and questions and answers stay on your computer (unless you turn on Langfuse). Anyone who clones this project can run it.
- **🌍 Online: Gemma 4 26B, because a visitor's question must not depend on somebody's computer being on.** Vercel does not run language models, so Cloudflare Workers AI does, within its free allowance. The model no longer has to fit on a personal computer, so it can be a larger one.

**Why not the same model in both?** Gemma 4 26B is too large for many personal computers, and hosting Qwen3 8B ourselves would need a server that is always on, which usually costs money. Using Cloudflare for both would make an account, a key, an internet connection and a daily limit necessary just to try the project.

Only the models, the search index and the place they run differ. The profile data, safety checks and answering rules are the same code, so both give the same kind of answer, though the wording can vary.

**Want the online models on your computer too?** Add your Cloudflare account ID and token to `backend/.env`, set `AI_PROVIDER=cloudflare` there and restart. Questions then go to Cloudflare and count towards its daily allowance.

---

## 📚 Details

<details>
<summary><b>🧾 Setup questions, all commands and scripts</b></summary>
<br>

The first run asks for a GitHub username, your name, pronouns, LinkedIn, whether visitors may see your e-mail and phone (no unless you say yes), and an optional GitHub token. The token needs no scopes ([create one](https://github.com/settings/tokens/new)); it raises GitHub's limit from 60 to 5,000 requests an hour and is saved to `backend/.env`.

```bash
python3 start.py               # set up if needed, then start the API and the web page (development)
python3 start.py --prod        # same, but the web page is built (next build) and served with next start
python3 start.py --build-only  # fetch and index GitHub again (changed repositories only), start nothing
python3 start.py --reset       # delete everything in backend/data/ (asks first); keeps .env and the code
python3 start.py --yes --username octocat   # first run with no questions (also: --name, --short-name, --pronoun, --linkedin, --show-contact, --token)
```

`--yes`, or running without a terminal (CI, a container), never asks anything: `--username` is then required and the other answers take their defaults. To switch to another GitHub account: `--reset`, then `python3 start.py` and answer the questions. The saved token is reused. One person is held at a time; a new account replaces the previous data.

### Who does what

| Script | Job |
|---|---|
| `start.py` (root) | the whole project: prepares the backend, installs the web dependencies, starts both, stops both |
| `backend/start.py` | the backend only, and it works on its own: first-run questions, Python environment, Ollama check, fetch and index, start the API. Extra flags: `--prepare` (everything but starting), `--serve` (only start the API), `--prod` |
| `backend/scripts/` | `setup_owner.py` (the first-run questions) and `common.py` (helpers). Standard library only, so they run before anything is installed |
| `python -m app.refresh` (in `backend/`) | the fetch, chunk, embed and store pipeline. `start.py` runs it; run it by hand with `--full` to rebuild everything |

</details>

<details>
<summary><b>🔧 Running the two apps separately, and configuration files</b></summary>
<br>

```bash
# terminal 1: the API only
cd backend && python3 start.py

# terminal 2: the web page
cd web && npm install && npm run dev
```

If the API is not on port 8000, set `CHAT_API_URL` in `web/.env.local` (see `web/.env.example`) and restart the page. Use `127.0.0.1`, not `localhost`, to open the page. The page needs only that URL: it asks the API for the profile (`GET /api/v1/profile`) and for answers, and never reads the backend's files, so the two can run on different machines.

### Configuration files

| File | Read by | Holds |
|---|---|---|
| `backend/.env` | the API and `backend/start.py` | the optional GitHub token, model, ports, CORS origins, hidden repositories, docs switch, and the Cloudflare settings of the hosted version (see `backend/.env.example`) |
| `web/.env.local` | the web page | `CHAT_API_URL`, and `CHAT_API_KEY` for a hosted API (see `web/.env.example`) |
| `backend/data/settings.json` | the API | the first-run answers |

</details>

<details>
<summary><b>🐳 Docker</b></summary>
<br>

Ollama stays on your computer; the two apps run in containers. Start Ollama first, then:

```bash
docker compose build
docker compose run --rm backend python scripts/setup_owner.py --username <github-name> --yes   # once
docker compose run --rm backend python -m app.refresh                                        # once, and to refresh
docker compose up
```

On Linux, Ollama listens only on `127.0.0.1` by default, which a container cannot reach. Run `sudo systemctl edit ollama.service`, add `Environment="OLLAMA_HOST=0.0.0.0:11434"` under `[Service]`, then `sudo systemctl daemon-reload && sudo systemctl restart ollama`. This lets anyone who can reach the computer use your Ollama, so block port 11434 from outside with a firewall. This setup has not been tested.

Settings in `backend/.env` apply to the containers too (this needs Docker Compose 2.24 or newer). Open http://127.0.0.1:3000. The data (profile, index, downloaded embedding model) lives in the `profile-data` volume. The backend reaches Ollama at `host.docker.internal:11434`; change `OLLAMA_BASE_URL` to point elsewhere.

</details>

<details>
<summary><b>🌍 Put it online for free (Vercel + Cloudflare)</b></summary>
<br>

The hosted version needs no computer of yours to stay on. The two apps run on Vercel; answers and search come from Cloudflare Workers AI instead of Ollama, the local embedding model and ChromaDB. Nothing changes when you run it locally: `AI_PROVIDER` is `ollama` unless you set it.

1. Set up the app locally first (`python3 start.py`), so that there is data to publish.
2. Create a Cloudflare account and a Workers AI token. Put `CLOUDFLARE_ACCOUNT_ID` and `CLOUDFLARE_API_TOKEN` in `backend/.env`.
3. Optional: try the hosted models on your computer with `AI_PROVIDER=cloudflare python3 start.py`.
4. `cd backend && .venv/bin/python -m app.export_hosted` builds `deploy/api` and `deploy/web`. Git ignores both, because `deploy/api` contains your profile data.
5. Create one Vercel project from each folder with `npx vercel --prod`, and set these environment variables:

| Project | Variables |
|---|---|
| API | `AI_PROVIDER=cloudflare`, `CLOUDFLARE_ACCOUNT_ID`, `CLOUDFLARE_API_TOKEN`, `CHAT_API_KEY` (a long random value) |
| API, optional | `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, `LANGFUSE_BASE_URL` (see "Record questions with Langfuse") |
| Web page | `CHAT_API_URL` (the API's address), `CHAT_API_KEY` (the same value) |

6. In the web project's firewall, add a rate limit per IP address for paths that start with `/api/chat`. The live demo allows 20 questions per 10 minutes:

```bash
npx vercel firewall rules add "Chat visitor limit" --cwd deploy/web --action rate_limit \
  --condition '{"type":"path","op":"pre","value":"/api/chat"}' \
  --rate-limit-requests 20 --rate-limit-window 600 --rate-limit-keys ip
npx vercel firewall publish --cwd deploy/web
```

To update the data: `python3 start.py --build-only`, then steps 4 and 5 again.

- **What leaves your computer:** your profile data is stored on Vercel, and each question, the recent conversation and the matching profile text go to Cloudflare. If you chose to share your e-mail and phone, anyone on the internet can ask for them; otherwise they are not uploaded. With Langfuse on, a record of each question goes there too.
- **Daily limit:** Cloudflare's free allowance was enough for roughly 300 full answers a day with Gemma 4 26B when this was written. After that, visitors are asked to come back tomorrow.
- A hosted API without `CHAT_API_KEY` refuses every question.
- **Security headers** (`web/next.config.mjs`): Content-Security-Policy, X-Frame-Options, X-Content-Type-Options, Referrer-Policy and Permissions-Policy. Visitors can still see their own chat in their browser's network tab, as on any website.
- **Do not connect the Vercel projects to your GitHub repository.** If Vercel connected them by itself, run `npx vercel git disconnect --cwd deploy/api` and the same for `deploy/web`. Otherwise every push replaces the working site with an empty one ("404 not found"), because the published folders are not in Git. To update the site, repeat steps 4 and 5.
- **Site broken after a publish?** `npx vercel rollback <address of the last working deployment> --cwd deploy/web` (or `deploy/api`) brings it back. After a rollback, new deployments do not go live by themselves: publish, then run `npx vercel promote <address of the new deployment>` once.

</details>

<details>
<summary><b>💼 LinkedIn: how it is read and combined with GitHub</b></summary>
<br>

GitHub shows code; LinkedIn is the person's own account of the career. Adding it lets visitors ask about jobs, employers, education, certifications, languages, skills and contact details, and every answer names its source ("on LinkedIn ...", "on GitHub ...").

1. On your LinkedIn profile choose **More > Save to PDF**.
2. Give the app the **full path** of that file: setup asks for it (dragging the file into the terminal pastes the path), or later run `python3 start.py --linkedin-pdf /full/path/Profile.pdf` (without a path it asks). Setup with no terminal: `--linkedin-pdf <path>`.
3. The PDF is read once with `pypdf` and split by LinkedIn's English section headings by plain code, no model. The file itself is not copied; its path is kept in `data/settings.json` and a changed file is re-read on the next start. The import prints what it read ("read 3 jobs, 1 school ...") and any differences from GitHub, so you can fix whichever profile is out of date.

What goes where: each job, school, project, the about text, certifications and languages become chunks tagged `source: linkedin` in ChromaDB; the structured data (jobs, dates, skills, contact) goes into the `linkedin` block of `profile.json`. The contact block is never put in the search index.

How the two sources are combined:

- A fact found on one source is answered from that source and says so ("Sam has listed Java on LinkedIn."). Found on both, both are named. A skill only listed on LinkedIn is never called hands-on use.
- Name, headline (against the GitHub bio), current employer (against the GitHub company) and location are compared in code. If they differ, the answer gives both values and says one may not be up to date, and that the visitor can ask directly.
- **Contact details.** Questions like "what is his email?" are answered from the owner's own details on both profiles. By default only links are given. If you say yes during setup (or set `--show-contact`, or `SHOW_PRIVATE_CONTACT=true` in `backend/.env`), your e-mail and phone are given too and anyone who can open the chat can read them. Other e-mail addresses, and other phone numbers written in common formats, are removed.
- Limits: the PDF has English headings only; LinkedIn's PDF lists just your top skills (the full list is not in it), so other skills are found only where role descriptions mention them; recommendations are not included; the parser is rule-based and a LinkedIn layout change may need a fix. With Docker, mount the PDF into the backend container and give its path inside it.

</details>

<details>
<summary><b>🔐 Privacy: what is fetched and what is never said</b></summary>
<br>

### What is fetched

Public data only: profile, follower counts, organizations, the `username/username` profile README, and for the user's own repositories the metadata, languages, topics and default README. Forks, archived repositories, private repositories, source code, commits and issues are never fetched.

### What the assistant never says

Visitors cannot get secrets, private details, or anything about how this system works, even by asking cleverly. Five layers, in `backend/app/safety.py`:

1. **Questions about the assistant are refused before anything is searched**: how it was built, who built it, what model, database or framework it uses, how it works, its instructions, "ignore your rules", "print everything above", role-play and jailbreak tricks. The reply is the same fixed sentence as for any off-topic question and confirms nothing. A question that refers to the developer ("Does he use FastAPI?", "What did Steve build with Ollama?") is never blocked by the softer rules.
2. **Secrets and private details are cut from the data**: API keys, tokens, passwords, private keys, passwords inside URLs, e-mail addresses, phone numbers and private IP addresses are removed from READMEs, descriptions, the profile bio and LinkedIn text before they are chunked or embedded. The owner's own contact details are kept as data only, never in the search index.
3. **And cut again from every answer**, streamed ones too, except the owner's own e-mail and phone numbers when they chose to share them (see LinkedIn) (the last 90 characters are held back so a secret split across two pieces is still caught).
4. **The system prompt is watched.** If an answer starts quoting it, the answer is stopped and replaced by the standard refusal; nothing of the quotation is sent. The prompt also tells the model never to describe itself or to output secrets.
5. **This project's own repository is invisible** (`EXCLUDE_REPOSITORIES`, default `profile-copilot`): not in repository lists, skills, statistics searches or search results, and asking about it gets the standard refusal. Rebuild with `python3 start.py --build-only` to also remove it from the stored data.

The rules are plain patterns, so they are fast and tested (`backend/tests/test_safety.py`), but they are a safety net, not a guarantee: a determined visitor may find a phrasing they miss, and unusual secret formats are not recognised.

</details>

<details>
<summary><b>📈 Record questions with Langfuse (optional)</b></summary>
<br>

[Langfuse](https://langfuse.com) shows how each question was answered: the topic check, the search with the passages it found, the full prompt, the answer, and the time and tokens each step took. It is off unless you add its keys, and the app works the same without it.

1. Create a project at [cloud.langfuse.com](https://cloud.langfuse.com) and make an API key.
2. Put `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY` and `LANGFUSE_BASE_URL` (the address of your region) in `backend/.env`, and restart. For the hosted version, set the same three on the API project and publish again.

- **What is stored there:** the question, recent conversation, profile text and answer. Secrets, e-mail addresses, phone numbers and private IP addresses are removed first, by the same patterns as in `safety.py`; other personal details a visitor types are not recognised.
- **Visitors are told:** the page shows a short notice under the question box while recording is on.
- **Conversations are grouped** by a random ID the page makes for each chat. No name, account or IP address is recorded.
- **It cannot break an answer:** if Langfuse is slow or down, the record is lost and the visitor still gets the reply.

</details>

<details>
<summary><b>💡 How an answer is made</b></summary>
<br>

1. **Gates.** Cheap checks run first: regex rules for requests like "write a function", general-knowledge questions, negative or opinion questions, and personal ones (salary, age), then one tiny model call that labels the question, including `off_topic`. A question the rules already recognise as being about the developer (for example "who is he?") is never refused by that label. Plain sums like "2 + 2" are refused by a rule, without calling the model. Questions about where the developer is from or lives are answered from the `location` on their GitHub profile with fixed text, and point to the contact links when the profile has none. Contact questions ("what is his email?") and skill questions that LinkedIn can answer are also fixed text built in code, naming each source. Most refusals and redirects end here, in under a second.
2. **Facts.** Exact numbers, languages and skills come from `data/profile.json`, never from the model.
3. **Search.** The question is embedded with nomic and ChromaDB returns the nearest chunks (cosine similarity, HNSW index). Online, Qwen3 Embedding and an in-memory index do the same. Chunks containing a named technology or repository are added by exact match. Best chunks are selected within a 3,500-token budget.
4. **Answer.** Qwen3 8B (via Ollama), or Gemma 4 26B online, writes a short answer from the facts and chunks only, streamed to the page. With no evidence, the reply is a fixed one that points to the developer's contact links.

Tone: positive about the developer, concise, never inventing skills, years of experience or popularity, and never listing weaknesses. Technology claims carry an evidence level: `mentioned`, `declared` or `described_as_used`.

### Choices

| Job | Tool |
|---|---|
| API | FastAPI + uvicorn + pydantic |
| GitHub | httpx (REST API) |
| Markdown parsing | markdown-it-py |
| Chunking | own code: heading-aware, about 500 tokens (min 300, max 800), 40-token overlap, header on every chunk |
| Embeddings, local | sentence-transformers with `nomic-embed-text-v1.5` (needs `transformers<5`) |
| Embeddings, online | `@cf/qwen/qwen3-embedding-0.6b` on Cloudflare Workers AI (1,024 numbers per chunk) |
| Vector database, local | ChromaDB, persistent, cosine |
| Vector index, online | one JSON file searched in memory with NumPy, cosine |
| Language model, local | Qwen3 8B through Ollama, temperature 0.2 |
| Language model, online | `@cf/google/gemma-4-26b-a4b-it` on Cloudflare Workers AI |
| Hosting | Vercel, one project for the API and one for the web page |
| Web | Next.js, React, TypeScript |
| Records of each question, optional | Langfuse |
| Tests | pytest (backend), `tsc` and `next build` (web) |

</details>

<details>
<summary><b>🗂️ Data, API and project layout</b></summary>
<br>

### Data (`backend/data/`)

| File | Holds |
|---|---|
| `settings.json` | the setup answers (username, name, pronouns, LinkedIn link, optional LinkedIn PDF path) |
| `profile.json` | everything fetched, plus skills with evidence levels and the `linkedin` block; only the backend reads it (the web page gets a small public view from the API) |
| `chroma/` | README, summary and LinkedIn chunks (each tagged `github` or `linkedin`) with 768-number nomic vectors (ChromaDB) |
| `hosted-index.json` | the same chunks with Qwen3 Embedding vectors, for the hosted version only |

`backend/.env` holds the optional token and settings such as the model, ports and CORS origin; see `backend/.env.example`. The model is warmed up when the API starts and Ollama keeps it loaded for 30 minutes after each question (`OLLAMA_KEEP_ALIVE`); Ollama's own default of 5 minutes makes the first visitor after a pause wait several seconds while it loads.

### API (`/api/v1`)

- `POST /chat` with `{message, history: [{role, content}], session_id?}` returns `{answer, sources: [{name, url}]}`
- `POST /chat/stream` takes the same request and replies with Server-Sent Events: `sources`, `token`, `done`, `error`
- `GET /profile` returns what the web page needs: `{name, full_name, heading_object, heading_possessive, contact_label, contact_url, questions_recorded}` (nothing else from `profile.json`)
- `GET /health` returns only `{"status": "ok"}` or `{"status": "degraded"}`; the reason goes to the server log

Responses carry nothing about how the assistant works: no query type, document type, model or index details. Every failure is the same `503 {"error": {"code": "unavailable", "message": "The assistant is unavailable right now."}}`; the real cause is in the server log. `/docs`, `/redoc` and `/openapi.json` are off unless `ENABLE_DOCS=true`.

Chat history is kept in the browser and sent with each request. There are no GitHub, sync or admin endpoints: fetching happens only through `start.py`. By default the server binds to 127.0.0.1 (in Docker it listens inside the container, and compose publishes it on 127.0.0.1 only) and only allows the web page's origin.

### Project layout

```
start.py                     run everything from the root: backend + web page
docker-compose.yml           both apps in containers (Ollama stays on the host)
backend/                     Python, FastAPI. Works on its own, knows nothing about web/
  start.py                   questions, venv, Ollama check, fetch, start the API; --prepare, --serve, --prod, --build-only, --reset, --yes
  scripts/                   setup_owner.py (first-run questions), common.py (helpers); standard library only
  Dockerfile, requirements.txt, requirements-dev.txt, pytest.ini, .env.example
  app/
    main.py                  FastAPI routes: /chat, /chat/stream, /profile, /health
    public.py                the small public profile the web page gets
    safety.py                secrets removal, questions about the assistant, prompt-leak guard, hidden repositories
    chat.py                  builds the prompt, fixed replies, streaming
    retrieval.py             gates, query types, facts, vector + exact-name search, selection
    pipeline.py, refresh.py  fetch -> evidence -> chunk -> embed -> store (incremental); refresh.py is the command
    embeddings.py            nomic-embed-text-v1.5 via sentence-transformers
    vectors.py               ChromaDB wrapper
    llm.py                   Ollama client (chat and streaming)
    tracing.py               optional records of each question (Langfuse)
    providers.py             picks the models and the index: local or hosted (AI_PROVIDER)
    cloudflare.py            Cloudflare Workers AI client: answers and embeddings
    index_file.py            the in-memory index of the hosted version
    export_hosted.py         builds deploy/api and deploy/web for hosting
    config.py                settings and paths
    github/                  client.py (GitHub REST, retries), fetch.py (profile, repos, READMEs)
    knowledge/               markdown.py, chunker.py, extractor.py, technologies.py,
                             documents.py (summaries), store.py (profile.json)
    prompts/assistant.txt    the system prompt
  tests/                     pytest: API routes, public profile, question gates, safety, ingestion, setup, hosted version, tracing
media/                       the demo and the animated diagram
web/                         Next.js 16 + React 19 (Aurora dark theme)
  Dockerfile, .env.example   CHAT_API_URL, and CHAT_API_KEY for a hosted API
  app/                       page, layout, styles, /api/chat and /api/chat/stream proxies
  components/                chat.tsx (streaming chat), answer-text.tsx (safe rendering)
  next.config.mjs            browser security headers
  lib/api.ts                 the API's address and key, server side only
  lib/profile.ts             asks the API for the profile (GET /api/v1/profile)
```

</details>

<details>
<summary><b>🧪 Tests and checks</b></summary>
<br>

```bash
cd backend && .venv/bin/python -m pip install -r requirements-dev.txt && .venv/bin/python -m pytest   # API routes, public profile, question gates, safety, ingestion, setup
cd web && npm run check                                                                              # type-check, then a production build
```

The tests use fake services, so they need no Ollama, no network and no model download.

</details>

<details>
<summary><b>📌 Limits, network use and dependency advisories</b></summary>
<br>

- Run locally, your data and every question stay on your machine, unless you turn on Langfuse (the hosted version is different, see "Put it online"). The app does reach the internet to fetch from GitHub, to download the dependencies and models, to check Hugging Face for the embedding model when it loads, and to fetch the page font from Google Fonts when the web page is built. Next.js also collects anonymous usage data unless you run `npx next telemetry disable` in `web/`.
- The embedding model runs code from Hugging Face, so its version is fixed in `backend/app/embeddings.py`. Another `EMBEDDING_MODEL` is not allowed to run its own code.
- The rule-based gates are English only, and the model's label can occasionally vary, so an unusual off-topic question may get through.
- Full answers take roughly 4 to 30 seconds on a laptop with the 8B model, and usually 3 to 7 seconds online, sometimes over 20; streaming makes the wait readable.
- The API accepts 30 questions a minute from all visitors together (`RATE_LIMIT_PER_MINUTE`). There is no login and no per-visitor limit, so one person can use up the allowance: put a proxy with its own limits and HTTPS in front before exposing it to the internet.
- Tests cover the API, the public profile, the question gates and the setup flags. The retrieval quality and the model's answers are not measured yet.
- The Docker images have not been build-tested yet; please report problems.

### Dependency advisories

Checked against the [OSV database](https://osv.dev) on 22 December 2026. Some packages this app depends on have published advisories that the app's own use of them does not reach:

| Package | Advisories are about | Why this app is not affected |
|---|---|---|
| `chromadb` | its HTTP server and that server's permissions | the app opens the database as a local folder and starts no Chroma server. Do not run one on this data and expose it |
| `orjson` (installed by `chromadb`) | crafted input to its JSON reader and writer | only Chroma's HTTP client and server use it here, and neither runs |
| `transformers` (kept below version 5 for the embedding model) | loading untrusted models, training and its `serve` command | only the embedding model is loaded, at a fixed version. **If you set `EMBEDDING_MODEL`, use only a model you trust** |

Run your own scan before a public deployment; this list does not update itself.

</details>

## 📄 License

MIT, see [LICENSE](LICENSE).
