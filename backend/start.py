#!/usr/bin/env python3
"""One command to set up and run the assistant.

    python3 start.py              first run: asks a few questions, installs, fetches GitHub, starts the API
    python3 start.py --web        same, and also start the web page at http://127.0.0.1:3000
    python3 start.py --build-only fetch and index, but do not start the server
    python3 start.py --reset      delete everything in data/ (answers, fetched data, index); keeps .env (token)

To use another GitHub account: --reset, then run it again and answer the questions.

Uses only the Python standard library, so it runs before anything is installed."""

import getpass
import socket
import hashlib
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
SETTINGS = DATA / "settings.json"
ENV = ROOT / ".env"
WEB = ROOT.parent / "web"
VENV = ROOT / ".venv"
VENV_PY = VENV / "bin" / "python"
REQ = ROOT / "requirements.txt"
HASH = ROOT / ".requirements.hash"
MODEL = os.environ.get("OLLAMA_MODEL", "qwen3:8b")
OLLAMA = os.environ.get("OLLAMA_BASE_URL", "http://localhost:11434")
API = "https://api.github.com"


def ask(prompt: str, default: str = "") -> str:
    suffix = f" [{default}]" if default else ""
    answer = input(f"{prompt}{suffix}: ").strip()
    return answer or default


def github_get(path: str, token: str = ""):
    request = urllib.request.Request(API + path, headers={"Accept": "application/vnd.github+json", "User-Agent": "profile-copilot", **({"Authorization": f"Bearer {token}"} if token else {})})
    with urllib.request.urlopen(request, timeout=15) as response:
        return json.load(response)


def read_env() -> dict:
    values = {}
    if ENV.exists():
        for line in ENV.read_text().splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                key, _, value = line.partition("=")
                values[key.strip()] = value.strip()
    return values


def write_env(values: dict) -> None:
    ENV.write_text("".join(f"{k}={v}\n" for k, v in values.items()))
    ENV.chmod(0o600)  # the token is a secret: owner-only


# ---------------------------------------------------------------- questions

def setup() -> dict:
    print("\nLet's set up your portfolio assistant. Nothing leaves this computer except calls to GitHub.\n")
    env = read_env()
    token = env.get("GITHUB_TOKEN", "")
    while True:
        username = ask("What is your GitHub username").lstrip("@")
        if not re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})", username or ""):
            print("  That doesn't look like a GitHub username (letters, digits and hyphens).")
            continue
        try:
            user = github_get(f"/users/{username}", token)
            break
        except urllib.error.HTTPError as error:
            if error.code == 404:
                print("  GitHub doesn't know that user. Try again.")
            elif error.code in (401, 403, 429):
                print("  GitHub is limiting requests without a token (or rejected the one saved in .env).")
                print("  Create one at https://github.com/settings/tokens/new (no scopes needed), then paste it here.")
                token = getpass.getpass("  GitHub token (hidden): ").strip()
                if token:
                    env["GITHUB_TOKEN"] = token
                    write_env(env)
                    print("  Saved to .env (readable only by you). Trying again.")
            else:
                print(f"  GitHub answered {error.code}; try again.")
        except OSError:
            print("  Could not reach GitHub. Check your connection and try again.")
    print(f"  Found {user.get('name') or user['login']} (@{user['login']}), {user.get('public_repos', 0)} public repositories.\n")

    first = (user.get("name") or user["login"]).split()[0]
    short_name = ask("What name should the assistant call you", first)
    full_name = ask("Your full name (shown on the portfolio)", user.get("name") or short_name)
    pronoun = ""
    while pronoun not in ("he", "she", "they"):
        pronoun = ask("Which pronouns should it use: he, she or they", "they").lower()

    linkedin = ""
    try:
        for account in github_get(f"/users/{user['login']}/social_accounts", token):
            if "linkedin.com" in account.get("url", ""):
                linkedin = account["url"]
                print(f"  Your GitHub profile already links LinkedIn: {linkedin}")
    except (urllib.error.HTTPError, OSError):
        pass
    if not linkedin:
        linkedin = ask("Your LinkedIn profile link (press Enter to skip)")
        if linkedin and not linkedin.startswith("http"):
            linkedin = "https://" + linkedin

    if not token:
        print("\nA GitHub token is optional. Without one GitHub allows 60 requests an hour, which is enough for a first run.")
        token = getpass.getpass("GitHub token (press Enter to skip): ").strip()
        if token:
            env["GITHUB_TOKEN"] = token
            write_env(env)
            print("  Saved to .env (readable only by you).")

    owner = {"github_username": user["login"], "name": full_name, "short_name": short_name, "pronoun": pronoun, "linkedin": linkedin}
    DATA.mkdir(exist_ok=True)
    SETTINGS.write_text(json.dumps(owner, indent=2))
    print("\nSaved your answers to data/settings.json.")
    return owner


# ---------------------------------------------------------------- environment

MIN_PYTHON = (3, 11)


def find_python() -> str:
    """The interpreter used to create the venv: this one if it is new enough, else the newest one installed."""
    if sys.version_info >= MIN_PYTHON:
        return sys.executable
    for version in ("3.13", "3.12", "3.11"):
        found = shutil.which(f"python{version}") or next((p for p in (f"/opt/homebrew/bin/python{version}", f"/usr/local/bin/python{version}") if os.path.exists(p)), None)
        if found:
            return found
    print(f"This project needs Python {MIN_PYTHON[0]}.{MIN_PYTHON[1]} or newer, but this computer has {sys.version.split()[0]}.")
    print("Install one (for example `brew install python@3.12` or https://www.python.org/downloads/) and run this again.")
    sys.exit(1)


def venv_is_usable() -> bool:
    if not VENV_PY.exists():
        return False
    result = subprocess.run([str(VENV_PY), "-c", f"import sys; sys.exit(sys.version_info < {MIN_PYTHON})"])
    return result.returncode == 0


def ensure_venv() -> None:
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


def ollama_ready() -> bool:
    try:
        with urllib.request.urlopen(f"{OLLAMA}/api/tags", timeout=3) as response:
            names = [m["name"] for m in json.load(response).get("models", [])]
    except (OSError, ValueError):
        print(f"\nOllama is not running at {OLLAMA}. Install it from https://ollama.com and start it, then run this again.")
        print("(The data can still be built without it; only answering questions needs the model.)")
        return False
    if MODEL in names:
        return True
    if ask(f"\nThe model {MODEL} is not downloaded (about 5 GB). Download it now? (y/n)", "y").lower().startswith("y") and shutil.which("ollama"):
        return subprocess.run(["ollama", "pull", MODEL]).returncode == 0
    print(f"Run `ollama pull {MODEL}` before asking questions.")
    return False


def server_running() -> bool:
    env = {**os.environ, **read_env()}
    try:
        with socket.create_connection((env.get("APP_HOST", "127.0.0.1"), int(env.get("APP_PORT", "8000"))), timeout=1):
            return True
    except OSError:
        return False


def reset() -> int:
    """Delete everything in data/ (setup answers, fetched GitHub data, vector index). Keeps .env, the code and the venv."""
    if server_running():
        print("The assistant is still running. Stop it (Ctrl+C in its terminal) and run this again.")
        return 1
    if not DATA.exists():
        print("Nothing to delete.")
        return 0
    print("This will delete everything in data/:")
    for item in sorted(DATA.iterdir()):
        print(f"  data/{item.name}")
    print("Kept: .env (your GitHub token), the code and the Python environment.")
    if input("Delete? [y/N] ").strip().lower() not in ("y", "yes"):
        print("Nothing was deleted.")
        return 0
    shutil.rmtree(DATA)
    print("Deleted. Run `python3 start.py` to set up again.")
    return 0


def main() -> int:
    args = set(sys.argv[1:])
    if args - {"--build-only", "--reset", "--web"}:
        print(__doc__)
        return 2
    if "--reset" in args:
        return reset()
    set_up_now = not SETTINGS.exists()
    if set_up_now:
        setup()
    ensure_venv()
    ollama_ready()
    profile = DATA / "profile.json"
    if set_up_now or "--build-only" in args or not profile.exists():
        print("\nFetching from GitHub and building the knowledge base...\n")
        code = subprocess.run([str(VENV_PY), "-m", "app.refresh"], cwd=ROOT).returncode
        if code != 0:
            return code
    if "--build-only" in args:
        return 0
    env = {**os.environ, **read_env()}
    host, port = env.get("APP_HOST", "127.0.0.1"), env.get("APP_PORT", "8000")
    api_cmd = [str(VENV_PY), "-m", "uvicorn", "app.main:app", "--host", host, "--port", port]
    if "--web" not in args:
        print(f"\nStarting the assistant at http://{host}:{port}/api/v1  (Ctrl+C to stop)\n")
        try:
            return subprocess.run(api_cmd, cwd=ROOT, env=env).returncode
        except KeyboardInterrupt:
            return 0
    return run_with_web(api_cmd, env, host, port)


def run_with_web(api_cmd: list[str], env: dict, host: str, port: str) -> int:
    """Start the API and the Next.js page together; Ctrl+C stops both."""
    if not WEB.is_dir() or not shutil.which("npm"):
        print("The web page needs the web/ folder next to backend/ and Node.js (npm). Install Node.js, or start the page yourself.")
        return 1
    if not (WEB / "node_modules").exists():
        print("\nInstalling the web page dependencies (first time only)...\n")
        code = subprocess.run(["npm", "install"], cwd=WEB).returncode
        if code != 0:
            return code
    print(f"\nStarting the assistant at http://{host}:{port}/api/v1 and the web page at http://127.0.0.1:3000  (Ctrl+C stops both)\n")
    signal.signal(signal.SIGTERM, lambda *_: (_ for _ in ()).throw(KeyboardInterrupt()))  # `kill` stops both too
    api = subprocess.Popen(api_cmd, cwd=ROOT, env=env)
    web = subprocess.Popen(["npm", "run", "dev"], cwd=WEB, env={**os.environ, "CHAT_API_URL": f"http://{host}:{port}"})
    try:
        while api.poll() is None and web.poll() is None:  # if either stops, stop the other
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        for process in (web, api):  # only the two processes started above
            if process.poll() is None:
                process.terminate()
        for process in (web, api):
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (EOFError, KeyboardInterrupt):
        print("\nStopped. Run `python3 start.py` again whenever you are ready; your answers so far are kept.")
        sys.exit(130)
