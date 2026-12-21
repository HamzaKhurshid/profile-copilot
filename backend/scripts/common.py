"""Small helpers shared by the backend's launch scripts. Standard library only, because they run before
anything is installed."""

import os
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent  # the backend/ folder
DATA = BACKEND / "data"
SETTINGS = DATA / "settings.json"  # the first-run answers
ENV = BACKEND / ".env"  # the optional token and settings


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
