"""Configuration. Values come from environment variables or backend/.env; the owner's answers come from data/settings.json."""

import json
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
SETTINGS_FILE = DATA / "settings.json"  # the first-run answers
PROFILE_FILE = DATA / "profile.json"  # everything fetched from GitHub; only the backend reads it
CHROMA_DIR = DATA / "chroma"
HOSTED_INDEX_FILE = DATA / "hosted-index.json"  # the search index of the hosted version; see app/export_hosted.py
PRONOUNS = {"he": "he/him", "she": "she/her", "they": "they/them"}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT / ".env", extra="ignore")

    github_token: str = ""
    github_api_url: str = "https://api.github.com"
    max_repositories: int = 200
    max_readme_bytes: int = 300_000

    # "ollama": everything on this computer. "cloudflare": answers and search come from Cloudflare Workers AI (hosted version).
    ai_provider: Literal["ollama", "cloudflare"] = "ollama"
    cloudflare_account_id: str = ""
    cloudflare_api_token: str = ""
    cloudflare_model: str = "@cf/google/gemma-4-26b-a4b-it"
    cloudflare_embedding_model: str = "@cf/qwen/qwen3-embedding-0.6b"
    cloudflare_timeout: float = 45.0
    cloudflare_min_similarity: float = 0.35

    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "qwen3:8b"
    ollama_temperature: float = 0.2
    ollama_num_ctx: int = 8192
    ollama_max_tokens: int = 350
    ollama_timeout: float = 180.0
    ollama_keep_alive: str = "30m"  # how long Ollama keeps the model in memory after a call (its default is 5m)

    embedding_model: str = "nomic-ai/nomic-embed-text-v1.5"
    embedding_batch_size: int = 16

    chunk_target: int = 500
    chunk_min: int = 300
    chunk_max: int = 800
    chunk_overlap: int = 40

    top_k: int = 8
    min_similarity: float = 0.35
    context_tokens: int = 3500
    history_turns: int = 6

    # Repositories the assistant must know nothing about (this project itself, by default). Comma-separated names.
    exclude_repositories: str = "profile-copilot"
    show_private_contact: bool = False  # set only to override the setup answer; see private_contact_allowed()
    rate_limit_per_minute: int = 30  # questions accepted per minute, all visitors together; 0 = no limit
    chat_api_key: str = ""  # when set, only callers that send it (the web page) may use the API; always needed when hosted
    enable_docs: bool = False  # /docs and /openapi.json describe the whole API: off unless asked for (ENABLE_DOCS=true)

    # Optional: record how each question was answered in Langfuse (see app/tracing.py). Off unless both keys are set.
    langfuse_public_key: str = ""
    langfuse_secret_key: str = ""
    langfuse_base_url: str = "https://cloud.langfuse.com"

    app_host: str = "127.0.0.1"
    app_port: int = 8000
    cors_origins: str = "http://127.0.0.1:3000,http://localhost:3000"

    @property
    def excluded_repositories(self) -> frozenset[str]:
        return frozenset(n.strip().lower() for n in self.exclude_repositories.split(",") if n.strip())

    @property
    def similarity_cutoff(self) -> float:
        """Each search model scores on its own scale, so each has its own cutoff."""
        return self.cloudflare_min_similarity if self.ai_provider == "cloudflare" else self.min_similarity

    @property
    def records_questions(self) -> bool:
        return bool(self.langfuse_public_key and self.langfuse_secret_key)

    @property
    def cors_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()


def load_owner() -> dict | None:
    """The answers given in start.py: github_username, name, short_name, pronoun, linkedin."""
    try:
        return json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def is_hosted() -> bool:
    """True in the folder made by app/export_hosted.py, which marks its settings.json."""
    return bool((load_owner() or {}).get("hosted"))


def private_contact_allowed(settings: Settings) -> bool:
    """May the assistant give the owner's own e-mail and phone? No, unless the owner said so during setup.
    SHOW_PRIVATE_CONTACT in the environment or backend/.env, when set, wins over that answer."""
    if "show_private_contact" in settings.model_fields_set:
        return settings.show_private_contact
    return bool((load_owner() or {}).get("show_private_contact"))
