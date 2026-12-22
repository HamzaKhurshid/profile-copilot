"""What we fetch from GitHub. Nothing else is ever requested:
profile, follower counts, organizations, the profile README, and for the owner's own repositories
their metadata, languages and default README. Forks and archived repositories are skipped completely."""

import base64
import binascii
from dataclasses import dataclass, field

from app.github.client import GitHubClient

RAW = "application/vnd.github.raw+json"


@dataclass
class Readme:
    text: str
    sha: str
    url: str
    path: str
    truncated: bool = False


def _cut(text: str, max_bytes: int) -> tuple[str, bool]:
    data = text.encode("utf-8")
    if len(data) <= max_bytes:
        return text, False
    cut = data[:max_bytes].decode("utf-8", errors="ignore")
    return (cut[: cut.rfind("\n")] if "\n" in cut else cut), True


def fetch_readme(client: GitHubClient, owner: str, name: str, max_bytes: int) -> Readme | None:
    response = client.get(f"/repos/{owner}/{name}/readme", allow_404=True)
    if response is None:
        return None
    body = response.json()
    text = ""
    if body.get("encoding") == "base64" and body.get("content"):
        try:
            text = base64.b64decode(body["content"]).decode("utf-8", errors="replace")
        except (binascii.Error, ValueError):
            text = ""
    if not text and body.get("size", 0) > 0:
        raw = client.get(f"/repos/{owner}/{name}/readme", accept=RAW, allow_404=True)
        text = raw.text if raw is not None else ""
    if not text.strip() or "\x00" in text[:2000]:
        return None
    text, truncated = _cut(text, max_bytes)
    return Readme(text, body.get("sha", ""), body.get("html_url", ""), body.get("path", "README.md"), truncated)


@dataclass
class Profile:
    username: str
    name: str | None
    bio: str | None
    company: str | None
    location: str | None
    website: str | None
    avatar_url: str | None
    url: str
    followers: int
    following: int
    public_repos: int
    created_at: str | None
    organizations: list[dict] = field(default_factory=list)
    email: str | None = None  # only if the owner made it public on GitHub


def fetch_profile(client: GitHubClient, username: str) -> Profile:
    body = client.get(f"/users/{username}").json()
    orgs = client.get(f"/users/{username}/orgs", allow_404=True)
    return Profile(
        username=body["login"], name=body.get("name"), bio=body.get("bio"), company=body.get("company"),
        location=body.get("location"), website=body.get("blog") or None, avatar_url=body.get("avatar_url"),
        url=body["html_url"], followers=body.get("followers", 0), following=body.get("following", 0),
        public_repos=body.get("public_repos", 0), created_at=body.get("created_at"),
        organizations=[{"name": o["login"], "url": f"https://github.com/{o['login']}"} for o in (orgs.json() if orgs else [])],
        email=body.get("email") or None,
    )  # fmt: skip


def fetch_social_accounts(client: GitHubClient, username: str) -> list[dict]:
    """Used only by setup, to see whether the profile already lists a LinkedIn link."""
    response = client.get(f"/users/{username}/social_accounts", allow_404=True)
    return response.json() if response else []


@dataclass
class Repo:
    id: int
    name: str
    owner: str
    description: str | None
    url: str
    homepage: str | None
    primary_language: str | None
    stars: int
    forks: int
    topics: list[str]
    created_at: str | None
    pushed_at: str | None
    languages: dict[str, int] = field(default_factory=dict)


def fetch_repositories(client: GitHubClient, username: str, limit: int) -> tuple[list[Repo], int]:
    """The owner's own, public, non-fork, non-archived repositories, and how many were skipped."""
    items = client.paginate(f"/users/{username}/repos", {"type": "owner", "sort": "pushed"}, limit)
    repos, skipped = [], 0
    for item in items:
        if item.get("private"):
            continue
        if item["name"].lower() == username.lower():
            continue  # the special profile repository: its README feeds the profile section, it is not a project
        if item.get("fork") or item.get("archived"):
            skipped += 1
            continue
        repos.append(
            Repo(
                id=item["id"], name=item["name"], owner=item["owner"]["login"], description=item.get("description"),
                url=item["html_url"], homepage=item.get("homepage") or None, primary_language=item.get("language"),
                stars=item.get("stargazers_count", 0), forks=item.get("forks_count", 0), topics=item.get("topics") or [],
                created_at=item.get("created_at"), pushed_at=item.get("pushed_at"),
            )
        )  # fmt: skip
    return repos, skipped


def fetch_languages(client: GitHubClient, owner: str, name: str) -> dict[str, int]:
    response = client.get(f"/repos/{owner}/{name}/languages", allow_404=True)
    return response.json() if response else {}


def fetch_profile_readme(client: GitHubClient, username: str, max_bytes: int) -> Readme | None:
    """The README of the special `username/username` repository, where people describe themselves."""
    return fetch_readme(client, username, username, max_bytes)
