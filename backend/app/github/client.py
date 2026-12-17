"""A small GitHub REST client. It only ever sends GET requests."""

import time

import httpx

from app.config import Settings


class GitHubError(Exception):
    pass


class GitHubNotFound(GitHubError):
    pass


class GitHubClient:
    def __init__(self, settings: Settings, transport: httpx.BaseTransport | None = None):
        headers = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "profile-copilot"}
        if settings.github_token:
            headers["Authorization"] = f"Bearer {settings.github_token}"
        self.http = httpx.Client(base_url=settings.github_api_url, headers=headers, timeout=20.0, transport=transport)
        self.requests = 0

    def get(self, path: str, params: dict | None = None, *, allow_404: bool = False, accept: str | None = None):
        for attempt in range(4):
            try:
                response = self.http.get(path, params=params, headers={"Accept": accept} if accept else None)
            except httpx.TransportError as error:
                if attempt == 3:
                    raise GitHubError(f"Could not reach GitHub: {type(error).__name__}") from error
                time.sleep(2**attempt)
                continue
            self.requests += 1
            if response.status_code >= 500 and attempt < 3:
                time.sleep(2**attempt)
                continue
            if response.status_code == 404:
                if allow_404:
                    return None
                raise GitHubNotFound(f"GitHub says '{path}' does not exist.")
            if response.status_code in (403, 429) and response.headers.get("x-ratelimit-remaining") == "0":
                reset = int(response.headers.get("x-ratelimit-reset", "0"))
                raise GitHubError(
                    f"GitHub rate limit reached; it resets in about {max(1, (reset - int(time.time())) // 60)} minutes. "
                    "Add a GITHUB_TOKEN to backend/.env to raise the limit."
                )
            if response.status_code == 401:
                raise GitHubError("GitHub rejected the token. Fix or remove GITHUB_TOKEN in backend/.env.")
            if response.status_code >= 400:
                raise GitHubError(f"GitHub returned {response.status_code} for '{path}'.")
            return response
        raise GitHubError("GitHub did not answer.")

    def paginate(self, path: str, params: dict | None = None, limit: int | None = None) -> list[dict]:
        items: list[dict] = []
        url, query = path, {**(params or {}), "per_page": 100}
        while url:
            response = self.get(url, query)
            items.extend(response.json())
            if limit and len(items) >= limit:
                return items[:limit]
            url, query = response.links.get("next", {}).get("url"), None
        return items
