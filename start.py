#!/usr/bin/env python3
"""Run the whole project: the Python API (backend/) and the web page (web/).

    python3 start.py              set up (first run), then start the API and the web page
    python3 start.py --prod       same, but the web page is built and served the production way
    python3 start.py --build-only fetch and index GitHub again, start nothing
    python3 start.py --reset      delete everything in backend/data/ (asks first)
    python3 start.py --yes --username octocat    first run without any question

Setup and the API belong to backend/start.py, which also works on its own (`cd backend && python3 start.py`).
This script adds the web page on top: it prepares the backend, installs the web dependencies, starts both,
and stops both on Ctrl+C. Any flag it does not know is passed to backend/start.py (see `python3 backend/start.py -h`).
Uses only the Python standard library."""

import argparse
import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BACKEND_START = ROOT / "backend" / "start.py"
BACKEND_ENV = ROOT / "backend" / ".env"
WEB = ROOT / "web"
MIN_NODE = 20


def backend(*args: str) -> list[str]:
    return [sys.executable, str(BACKEND_START), *args]


def api_url() -> str:
    """Where the API will listen: backend/.env wins over the environment, as it does for the API itself."""
    values = {}
    if BACKEND_ENV.exists():
        for line in BACKEND_ENV.read_text().splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                key, _, value = line.partition("=")
                values[key.strip()] = value.strip()
    host = values.get("APP_HOST", os.environ.get("APP_HOST", "127.0.0.1"))
    port = values.get("APP_PORT", os.environ.get("APP_PORT", "8000"))
    return f"http://{host}:{port}"


def node_ok() -> bool:
    if not WEB.is_dir() or not shutil.which("npm") or not shutil.which("node"):
        print("The web page needs the web/ folder and Node.js (npm). Install Node.js 20 or newer, or run only the API: cd backend && python3 start.py")
        return False
    major = int(subprocess.run(["node", "-p", "process.versions.node.split('.')[0]"], capture_output=True, text=True).stdout.strip() or 0)
    if major < MIN_NODE:
        print(f"The web page needs Node.js {MIN_NODE} or newer, but this computer has {major}.")
        return False
    return True


def prepare_web(prod: bool) -> int:
    if not (WEB / "node_modules").exists():
        print("\nInstalling the web page dependencies (first time only)...\n")
        code = subprocess.run(["npm", "install"], cwd=WEB).returncode
        if code != 0:
            return code
    if prod:
        print("\nBuilding the web page...\n")
        return subprocess.run(["npm", "run", "build"], cwd=WEB).returncode
    return 0


def run_both(api_args: list[str], prod: bool) -> int:
    """Start the API and the web page together; Ctrl+C stops both."""
    url = api_url()
    web_env = {**os.environ, "CHAT_API_URL": url}
    web_cmd = ["npm", "run", "start" if prod else "dev"]
    print(f"\nStarting the API at {url}/api/v1 and the web page at http://127.0.0.1:3000  (Ctrl+C stops both)\n")
    signal.signal(signal.SIGTERM, lambda *_: (_ for _ in ()).throw(KeyboardInterrupt()))  # `kill` stops both too
    api = subprocess.Popen(backend("--serve", *api_args))
    web = subprocess.Popen(web_cmd, cwd=WEB, env=web_env)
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


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter, add_help=False)
    parser.add_argument("-h", "--help", action="store_true")
    parser.add_argument("--prod", action="store_true")
    parser.add_argument("--reset", action="store_true")
    parser.add_argument("--build-only", action="store_true")
    known, rest = parser.parse_known_args()
    if known.help:
        print(__doc__)
        return 0
    if os.name == "nt":
        print("This app runs on macOS and Linux. On Windows, try it inside WSL or with Docker (see README.md).")
        return 1

    forward = (["--reset"] if known.reset else []) + (["--build-only"] if known.build_only else []) + rest
    if known.reset or known.build_only:  # nothing to run: hand over to the backend script
        return subprocess.run(backend(*forward)).returncode

    code = subprocess.run(backend("--prepare", *rest)).returncode  # setup, venv, Ollama, fetch (only what is missing)
    if code != 0 or not node_ok():
        return code or 1
    code = prepare_web(known.prod)
    if code != 0:
        return code
    return run_both(["--prod"] if known.prod else [], known.prod)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("\nStopped.")
        sys.exit(130)
