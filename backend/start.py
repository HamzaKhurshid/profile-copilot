#!/usr/bin/env python3
"""Run the backend on its own: set it up if needed, then start the API. It knows nothing about the web page;
`python3 start.py` in the repository root starts both.

    python3 start.py              first run: asks a few questions, installs, fetches GitHub, then starts the API
    python3 start.py --prod       start the API the way a server should (proxy headers)
    python3 start.py --build-only fetch and index GitHub again (changed repositories only), start nothing
    python3 start.py --prepare    do everything up to starting the API (what the root start.py uses), start nothing
    python3 start.py --serve      only start the API; fails with a clear message if it was never set up
    python3 start.py --linkedin-pdf [PATH]  add or replace the LinkedIn profile PDF (asks for the full path if none given)
    python3 start.py --reset      delete everything in data/ (asks first); keeps .env (token), the code and the venv
    python3 start.py --yes        never ask a question: take defaults (needs --username on a first run)

To use another GitHub account: --reset, then run it again and answer the questions.

Uses only the Python standard library, so it runs before anything is installed."""

import argparse
import hashlib
import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "scripts"))
import setup_owner  # noqa: E402
from common import BACKEND, DATA, INDEX_SCHEMA, SETTINGS, ask, is_interactive, merged_env, resolve_pdf_path  # noqa: E402

VENV = BACKEND / ".venv"
VENV_PY = VENV / "bin" / "python"
REQ = BACKEND / "requirements.txt"
HASH = BACKEND / ".requirements.hash"
MIN_PYTHON = (3, 12)  # NumPy 2.5 needs it


# ---------------------------------------------------------------- environment

def find_python() -> str:
    """The interpreter used to create the venv: this one if it is new enough, else the newest one installed."""
    if sys.version_info >= MIN_PYTHON:
        return sys.executable
    for version in ("3.13", "3.12"):
        found = shutil.which(f"python{version}") or next((p for p in (f"/opt/homebrew/bin/python{version}", f"/usr/local/bin/python{version}") if os.path.exists(p)), None)
        if found:
            return found
    print(f"This project needs Python {MIN_PYTHON[0]}.{MIN_PYTHON[1]} or newer, but this computer has {sys.version.split()[0]}.")
    print("Install one (for example `brew install python@3.12` or https://www.python.org/downloads/) and run this again.")
    sys.exit(1)


def venv_is_usable() -> bool:
    if not VENV_PY.exists():
        return False
    return subprocess.run([str(VENV_PY), "-c", f"import sys; sys.exit(sys.version_info < {MIN_PYTHON})"]).returncode == 0


def ensure_venv() -> None:
    """Create backend/.venv and install requirements.txt. Does nothing when both are already current."""
    if VENV.exists() and not venv_is_usable():
        print(f"The existing environment uses an old Python (needs {MIN_PYTHON[0]}.{MIN_PYTHON[1]}+): recreating it...")
        shutil.rmtree(VENV)
        HASH.unlink(missing_ok=True)
    wanted = hashlib.sha256(REQ.read_bytes()).hexdigest()
    if VENV_PY.exists() and HASH.exists() and HASH.read_text() == wanted:
        return
    if not VENV_PY.exists():
        print("Creating the Python environment (once)...")
        subprocess.run([find_python(), "-m", "venv", str(VENV)], check=True)
    print("Installing dependencies (the first time takes a few minutes)...")
    subprocess.run([str(VENV_PY), "-m", "pip", "install", "-q", "-r", str(REQ)], check=True)
    HASH.write_text(wanted)


def ollama_target() -> tuple[str, str]:
    """The model and Ollama address the API will use: backend/.env wins over the environment."""
    env = merged_env()
    return env.get("OLLAMA_MODEL") or "qwen3:8b", env.get("OLLAMA_BASE_URL") or "http://localhost:11434"


def unsupported() -> str:
    """Why this computer cannot run the app, or "" when it can."""
    if os.name == "nt":
        return "This app runs on macOS and Linux. On Windows, try it inside WSL or with Docker (see README.md)."
    return ""


def ollama_ready(interactive: bool) -> bool:
    MODEL, OLLAMA = ollama_target()
    try:
        with urllib.request.urlopen(f"{OLLAMA}/api/tags", timeout=3) as response:
            names = [m["name"] for m in json.load(response).get("models", [])]
    except (OSError, ValueError):
        print(f"\nOllama is not running at {OLLAMA}. Install it from https://ollama.com and start it, then run this again.")
        print("(The data can still be built without it; only answering questions needs the model.)")
        return False
    if MODEL in names:
        return True
    if ask(f"\nThe model {MODEL} is not downloaded (about 5 GB). Download it now? (y/n)", "y", interactive).lower().startswith("y") and shutil.which("ollama"):
        return subprocess.run(["ollama", "pull", MODEL]).returncode == 0
    print(f"Run `ollama pull {MODEL}` before asking questions.")
    return False


def server_running() -> bool:
    env = merged_env()
    try:
        with socket.create_connection((env.get("APP_HOST", "127.0.0.1"), int(env.get("APP_PORT", "8000"))), timeout=1):
            return True
    except OSError:
        return False


# ---------------------------------------------------------------- steps

def reset(assume_yes: bool) -> int:
    """Delete everything in data/ (setup answers, fetched GitHub data, vector index). Keeps .env, the code and the venv."""
    if server_running():
        print("The assistant is still running. Stop it (Ctrl+C in its terminal) and run this again.")
        return 1
    if not DATA.exists():
        print("Nothing to delete.")
        return 0
    print("This will delete everything in backend/data/:")
    for item in sorted(DATA.iterdir()):
        print(f"  data/{item.name}")
    print("Kept: .env (your GitHub token), the code and the Python environment.")
    if not assume_yes and input("Delete? [y/N] ").strip().lower() not in ("y", "yes"):
        print("Nothing was deleted.")
        return 0
    shutil.rmtree(DATA)
    print("Deleted. Run `python3 start.py` to set up again.")
    return 0


def set_linkedin_pdf(given: str, interactive: bool) -> bool:
    """Save the path of the LinkedIn PDF in settings.json (asking for it when not given). True when it changed."""
    path = None
    for attempt in range(2):
        raw = given if given and attempt == 0 else ask("Path of the saved LinkedIn PDF, e.g. /Users/you/Downloads/Profile.pdf (Enter to cancel)", "", interactive)
        if not raw:
            return False
        path, problem = resolve_pdf_path(raw)
        if path:
            break
        print(problem)
    if not path:
        return False
    settings = json.loads(SETTINGS.read_text())
    settings["linkedin_pdf"] = str(path)
    SETTINGS.write_text(json.dumps(settings, indent=2))
    print(f"Saved {path}. It is read on the next build.")
    return True


def index_is_old() -> bool:
    """data/profile.json from before every chunk carried a source label: rebuild it once."""
    try:
        return (json.loads((DATA / "profile.json").read_text()).get("embedding") or {}).get("schema") != INDEX_SCHEMA
    except (OSError, ValueError):
        return False


def unfinished_repositories() -> int | None:
    """How many repositories an interrupted fetch saved (GitHub's hourly limit, for example); None when the data is complete."""
    try:
        profile = json.loads((DATA / "profile.json").read_text())
    except (OSError, ValueError):
        return None
    return len(profile.get("repositories", [])) if profile.get("partial") else None


def prepare(args: argparse.Namespace) -> int:
    """Everything except serving: the owner's answers, the venv, Ollama, and the fetched data."""
    interactive = is_interactive(args.yes)
    first_run = not SETTINGS.exists()
    if first_run:
        setup_owner.run(args, args.yes)
    elif args.linkedin_pdf is not None and set_linkedin_pdf(args.linkedin_pdf, interactive):
        args.build_only = True  # read the new PDF now
    ensure_venv()
    hosted_models = merged_env().get("AI_PROVIDER", "").strip().lower() == "cloudflare"
    if not hosted_models:
        ollama_ready(interactive)
    unfinished = unfinished_repositories() is not None
    if first_run or args.build_only or unfinished or index_is_old() or not (DATA / "profile.json").exists():
        print("\nThe last fetch from GitHub did not finish: continuing it...\n" if unfinished else "\nFetching from GitHub and building the knowledge base...\n")
        code = subprocess.run([str(VENV_PY), "-m", "app.refresh"], cwd=BACKEND, env=merged_env()).returncode
        if code != 0:
            saved = unfinished_repositories()
            if not unfinished or args.build_only or not saved:
                return code
            print(f"\nCould not finish yet, so starting with the {saved} {'repository' if saved == 1 else 'repositories'} fetched so far. The next start continues.")
        (DATA / "hosted-index.json").unlink(missing_ok=True)  # made from the old data
    if hosted_models and not (DATA / "hosted-index.json").exists():
        return subprocess.run([str(VENV_PY), "-m", "app.export_hosted", "--index-only"], cwd=BACKEND, env=merged_env()).returncode
    return 0


def api_command(prod: bool) -> tuple[list[str], dict, str]:
    env = merged_env()
    host, port = env.get("APP_HOST", "127.0.0.1"), env.get("APP_PORT", "8000")
    command = [str(VENV_PY), "-m", "uvicorn", "app.main:app", "--host", host, "--port", port, "--no-server-header"]
    if prod:
        command += ["--proxy-headers", "--log-level", "info"]
    return command, env, f"http://{host}:{port}/api/v1"


def serve(prod: bool) -> int:
    if not venv_is_usable() or not (DATA / "profile.json").exists():
        print("The backend is not set up yet. Run `python3 start.py` (it sets everything up, then starts).")
        return 1
    command, env, url = api_command(prod)
    print(f"\nStarting the assistant at {url}  (Ctrl+C to stop)\n")
    signal.signal(signal.SIGTERM, lambda *_: (_ for _ in ()).throw(KeyboardInterrupt()))  # `kill` stops the API too
    api = subprocess.Popen(command, cwd=BACKEND, env=env)
    try:
        return api.wait()
    except KeyboardInterrupt:
        return 0
    finally:  # never leave the API running when this script ends
        if api.poll() is None:
            api.terminate()
            try:
                api.wait(timeout=10)
            except subprocess.TimeoutExpired:
                api.kill()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--build-only", action="store_true", help="fetch and index again, start nothing")
    parser.add_argument("--prepare", action="store_true", help="set everything up, start nothing")
    parser.add_argument("--serve", action="store_true", help="only start the API")
    parser.add_argument("--prod", action="store_true", help="start the API the way a server should")
    parser.add_argument("--reset", action="store_true", help="delete everything in data/")
    parser.add_argument("--yes", action="store_true", help="never ask a question")
    setup_owner.add_arguments(parser)
    args = parser.parse_args()

    if problem := unsupported():
        print(problem)
        return 1
    if args.reset:
        return reset(args.yes)
    if args.serve:
        return serve(args.prod)
    code = prepare(args)
    if code != 0 or args.build_only or args.prepare:
        return code
    return serve(args.prod)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (EOFError, KeyboardInterrupt):
        print("\nStopped. Run `python3 start.py` again whenever you are ready; your answers so far are kept.")
        sys.exit(130)
