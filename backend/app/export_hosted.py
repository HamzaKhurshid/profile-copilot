"""python -m app.export_hosted [--index-only]: get the hosted version ready.

Reads the local data (never changes it), embeds the stored chunks with the hosted search model into
data/hosted-index.json, and assembles two folders to deploy: deploy/api and deploy/web. Both are ignored by git,
because deploy/api holds the profile data."""

import argparse
import json
import shutil
import sys
from pathlib import Path

from app.cloudflare import CloudflareEmbedder
from app.config import HOSTED_INDEX_FILE, ROOT, Settings, get_settings, private_contact_allowed
from app.index_file import write_index
from app.knowledge.store import read_profile
from app.llm import LLMUnavailable
from app.safety import hide_excluded, redact

PROJECT = ROOT.parent
DEPLOY = PROJECT / "deploy"
# What the hosted API imports. Taken from requirements.txt, so the versions are always the tested ones.
HOSTED_PACKAGES = ("fastapi", "pydantic", "pydantic-settings", "httpx", "markdown-it-py", "numpy", "langfuse")
WEB_SKIP = shutil.ignore_patterns("node_modules", ".next", ".env*", ".impeccable", ".vercel", "Dockerfile", ".dockerignore", "*.tsbuildinfo", ".DS_Store")
ENTRY = '"""Where the host finds the API."""\n\nfrom app.main import app  # noqa: F401\n'


def stored_chunks(settings: Settings) -> list[dict]:
    from app.vectors import VectorStore  # only needed here, on the owner's computer

    found = VectorStore().collection.get(include=["documents", "metadatas"])
    hidden = settings.excluded_repositories
    return [{"id": i, "text": redact(d), "meta": dict(m)} for i, d, m in zip(found["ids"], found["documents"], found["metadatas"], strict=True)
            if (m.get("repo") or "").lower() not in hidden]  # fmt: skip


def build_index(embedder: CloudflareEmbedder, chunks: list[dict], path: Path = HOSTED_INDEX_FILE) -> int:
    vectors = embedder.embed_documents([c["text"] for c in chunks])  # embed first: a failure leaves the old file alone
    write_index(path, embedder.fingerprint, [{**c, "vector": v} for c, v in zip(chunks, vectors, strict=True)])
    return len(chunks)


def public_copy(profile: dict, settings: Settings, contact_allowed: bool) -> dict:
    """The profile that is uploaded: no hidden repositories, no local file names, and no private contact details
    unless the owner chose to share them."""
    copy = json.loads(json.dumps(hide_excluded(profile, settings.excluded_repositories)))
    if linkedin := copy.get("linkedin"):
        linkedin.pop("source_file", None)
        if not contact_allowed and linkedin.get("contact"):
            linkedin["contact"]["emails"], linkedin["contact"]["phones"] = [], []
    if not contact_allowed and copy.get("github"):
        copy["github"]["email"] = ""
    return copy


def dependencies(requirements: str) -> list[str]:
    lines = [line.split("#")[0].strip() for line in requirements.splitlines()]
    wanted = [line for line in lines if line and line.split("~=")[0].split(">=")[0].split("[")[0] in HOSTED_PACKAGES]
    if len(wanted) != len(HOSTED_PACKAGES):
        raise RuntimeError(f"requirements.txt no longer lists all of {HOSTED_PACKAGES}")
    return wanted


def _fresh(folder: Path) -> None:
    """Empty a deploy folder but keep .vercel, which remembers the project it belongs to."""
    folder.mkdir(parents=True, exist_ok=True)
    for item in folder.iterdir():
        if item.name != ".vercel":
            shutil.rmtree(item) if item.is_dir() else item.unlink()


def assemble(profile: dict, settings: Settings, contact_allowed: bool, deploy: Path = DEPLOY, index: Path = HOSTED_INDEX_FILE) -> None:
    api, web = deploy / "api", deploy / "web"
    _fresh(api)
    shutil.copytree(ROOT / "app", api / "app", ignore=shutil.ignore_patterns("__pycache__", "export_hosted.py", "refresh.py", "pipeline.py", "vectors.py", "embeddings.py", "github"))
    (api / "index.py").write_text(ENTRY, encoding="utf-8")
    needs = ",\n".join(f'  "{d}"' for d in dependencies((ROOT / "requirements.txt").read_text(encoding="utf-8")))
    (api / "pyproject.toml").write_text(
        f'[project]\nname = "profile-copilot-api"\nversion = "1.0.0"\nrequires-python = ">=3.12"\ndependencies = [\n{needs},\n]\n\n[tool.vercel]\nentrypoint = "index:app"\n', encoding="utf-8")  # fmt: skip
    (api / "vercel.json").write_text('{"framework": "fastapi"}\n', encoding="utf-8")
    (api / "data").mkdir()
    shutil.copy(index, api / "data" / index.name)
    (api / "data" / "profile.json").write_text(json.dumps(public_copy(profile, settings, contact_allowed), ensure_ascii=False), encoding="utf-8")
    (api / "data" / "settings.json").write_text(json.dumps({"hosted": True, "show_private_contact": contact_allowed}), encoding="utf-8")
    _fresh(web)
    shutil.copytree(PROJECT / "web", web, ignore=WEB_SKIP, dirs_exist_ok=True)
    (web / "vercel.json").write_text('{"framework": "nextjs"}\n', encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--index-only", action="store_true", help="only build data/hosted-index.json (to try the hosted models on this computer)")
    args = parser.parse_args()
    settings, profile = get_settings(), read_profile()
    if not profile:
        print("There is no data yet. Run `python3 start.py` first.")
        return 1
    if not settings.cloudflare_account_id or not settings.cloudflare_api_token:
        print("Set CLOUDFLARE_ACCOUNT_ID and CLOUDFLARE_API_TOKEN in backend/.env first (see README.md).")
        return 1
    chunks = stored_chunks(settings)
    if not chunks:
        print("The search index is empty. Run `python3 start.py --build-only` first.")
        return 1
    try:
        print(f"Built the hosted index: {build_index(CloudflareEmbedder(settings), chunks)} chunks.")
    except LLMUnavailable as error:
        print(f"Could not build the hosted index: {error}")
        return 1
    if args.index_only:
        return 0
    allowed = private_contact_allowed(settings)
    assemble(profile, settings, allowed)
    print(f"Ready to deploy: {DEPLOY / 'api'} and {DEPLOY / 'web'}")
    print(f"Your e-mail and phone are {'INCLUDED: anyone on the internet can ask for them' if allowed else 'left out'}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
