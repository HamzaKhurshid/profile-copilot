"""Turn GitHub data into the text documents that get chunked and embedded."""

from datetime import datetime

from app.knowledge.extractor import strongest_levels
from app.knowledge.markdown import Parsed, lead_paragraph

LEVEL_PHRASES = {
    "described_as_used": "Technologies the README describes as used",
    "declared": "Technologies the README lists as requirements",
    "mentioned": "Technologies only mentioned in the README",
}


def pretty_date(iso: str | None) -> str:
    if not iso:
        return "unknown"
    d = datetime.fromisoformat(iso.replace("Z", "+00:00"))
    return f"{d.day} {d.strftime('%B %Y')}"


def percentages(languages: dict[str, int]) -> dict[str, float]:
    total = sum(languages.values())
    return {k: round(100 * v / total, 1) for k, v in languages.items()} if total else {}


def repository_summary(repo: dict, owner_name: str, parsed: Parsed | None, readme_evidence: list[dict]) -> str:
    lines = [
        f"Repository: {repo['name']}",
        f"This is an original repository by {owner_name}.",
        f"Description: {repo.get('description') or 'none given'}",
    ]
    if repo.get("primary_language"):
        lines.append(f"Primary language: {repo['primary_language']}")
    if repo.get("languages"):
        top = sorted(repo["languages"].items(), key=lambda kv: -kv[1])[:6]
        lines.append("Languages: " + ", ".join(f"{k} {v:g}%" for k, v in top))
    if repo.get("topics"):
        lines.append("Topics: " + ", ".join(repo["topics"]))
    lines.append(f"Stars: {repo['stars']}. Forks: {repo['forks']}.")
    lines.append(f"Created {pretty_date(repo.get('created_at'))}. Last pushed {pretty_date(repo.get('pushed_at'))}.")
    lines.append("README: " + ("available" if repo.get("has_readme") else "not available"))
    purpose = lead_paragraph(parsed) if parsed else ""
    if purpose:
        lines.append(f"What the project does, from its README: {purpose}")
    for level, names in strongest_levels(readme_evidence).items():
        lines.append(f"{LEVEL_PHRASES[level]}: {', '.join(names)}.")
    lines.append(f"Repository URL: {repo['url']}")
    return "\n".join(lines)


def profile_summary(owner: dict, github: dict, stats: dict) -> str:
    lines = [f"GitHub profile summary for {owner['short_name']} (@{github['username']})."]
    for label, key in (("Name on GitHub", "name"), ("Bio", "bio"), ("Company", "company"), ("Location", "location"), ("Website", "website")):
        if github.get(key):
            lines.append(f"{label}: {github[key]}")
    lines.append(f"GitHub member since {pretty_date(github.get('created_at'))}. Profile: {github['url']}")
    lines.append(f"{github['followers']} followers, following {github['following']}.")
    if github.get("organizations"):
        lines.append("Organizations: " + ", ".join(o["name"] for o in github["organizations"]) + ".")
    lines.append(f"{stats['repositories']} original repositories are indexed (forks and archived repositories are not counted).")
    if stats.get("top_languages"):
        lines.append("Main languages: " + ", ".join(stats["top_languages"]) + ".")
    if stats.get("top_repositories"):
        lines.append("Most starred repositories: " + ", ".join(stats["top_repositories"]) + ".")
    return "\n".join(lines)
