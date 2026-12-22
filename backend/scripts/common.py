"""Small helpers shared by the backend's launch scripts. Standard library only, because they run before
anything is installed."""

from __future__ import annotations

import os
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent  # the backend/ folder
DATA = BACKEND / "data"
SETTINGS = DATA / "settings.json"  # the first-run answers
ENV = BACKEND / ".env"  # the optional token and settings
INDEX_SCHEMA = 2  # keep equal to app/knowledge/store.py


def is_interactive(assume_yes: bool = False) -> bool:
    """False with --yes, or when nothing is typing at a terminal (CI, a container): never wait for an answer."""
    return not assume_yes and sys.stdin.isatty()


def ask(prompt: str, default: str = "", interactive: bool = True) -> str:
    """Ask a question, or take the default straight away when nobody can answer."""
    if not interactive:
        return default
    suffix = f" [{default}]" if default else ""
    answer = input(f"{prompt}{suffix}: ").strip()
    return answer or default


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


def merged_env() -> dict:
    """The process environment with backend/.env on top."""
    return {**os.environ, **read_env()}


def resolve_pdf_path(raw: str) -> tuple[Path | None, str]:
    """The full path a person typed or dragged into the terminal -> (file, "") or (None, what is wrong).
    Accepts surrounding quotes, backslash-escaped spaces and a leading ~."""
    text = raw.strip().strip("'\"").replace("\\ ", " ")
    if not text:
        return None, "No path given."
    path = Path(text).expanduser()
    if not path.exists():
        return None, f"No file at {path}."
    if not path.is_file():
        return None, f"{path} is a folder, not a PDF file."
    try:
        with path.open("rb") as handle:
            if handle.read(5) != b"%PDF-":
                return None, f"{path} is not a PDF."
    except OSError as error:
        return None, f"Cannot read {path} ({error.strerror})."
    return path.resolve(), ""
