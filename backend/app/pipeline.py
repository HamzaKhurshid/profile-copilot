"""The refresh pipeline: fetch from GitHub, write data/profile.json, and keep ChromaDB in step.

Incremental: a repository's languages and README are fetched only when it is new or changed since last time,
and a chunk is embedded only when its text is new. Repositories that vanished (or became forks or archived)
leave nothing behind."""

import hashlib
import logging
from collections.abc import Callable
from pathlib import Path

from app.config import Settings, load_owner
from app.embeddings import Embedder, EmbeddingError
from app.github.client import GitHubClient, GitHubError
from app.github.fetch import (
    Readme,
    fetch_languages,
    fetch_profile,
    fetch_profile_readme,
    fetch_readme,
    fetch_repositories,
)
from app.knowledge.chunker import Chunk, ChunkConfig, chunk_ids, chunk_markdown, chunk_plain
from app.knowledge.documents import percentages, profile_summary, repository_summary
from app.knowledge.extractor import from_metadata, from_readme
from app.knowledge.markdown import parse_markdown
from app.knowledge.store import INDEX_SCHEMA, now_iso, read_profile, write_profile
from app.knowledge.technologies import technologies_in
from app.linkedin.compare import differences
from app.linkedin.parse import PARSER_VERSION, LinkedInError, read_profile_pdf
from app.safety import redact
from app.vectors import VectorStore

LINKEDIN_REPO_ID = -2  # LinkedIn chunks share this id (-1 is the GitHub profile); repository clean-up must never touch it

log = logging.getLogger(__name__)
Progress = Callable[[str], None]


class Refresher:
    def __init__(self, settings: Settings, client: GitHubClient, embedder: Embedder, store: VectorStore, progress: Progress = print):
        self.settings, self.client, self.embedder, self.store, self.say = settings, client, embedder, store, progress
        self.cfg = ChunkConfig(settings.chunk_target, settings.chunk_min, settings.chunk_max, settings.chunk_overlap)
        self.stats = {"repositories_unchanged": 0, "repositories_refreshed": 0, "repositories_failed": 0, "repositories_removed": 0,
                      "chunks_embedded": 0, "chunks_removed": 0}  # fmt: skip

    # ---------- chunk storage ----------

    def _index(self, key: str, chunks: list[Chunk], base_meta: dict) -> list[str]:
        """Make the stored chunks of one document equal `chunks`, embedding only the ones that are new. Returns the ids."""
        if base_meta.get("source") not in ("github", "linkedin"):
            raise ValueError("every indexed document needs source: github or linkedin")
        ids = chunk_ids(key, chunks)
        existing = self.store.ids_for_documents(key)
        new = [i for i, cid in enumerate(ids) if cid not in existing]
        vectors = self.embedder.embed_documents([chunks[i].text for i in new])  # embed first: a failure changes nothing
        if new:
            self.store.add(
                [ids[i] for i in new], vectors, [chunks[i].text for i in new],
                [{**base_meta, "document": key, "section": chunks[i].section[:200], "technologies": ",".join(technologies_in(chunks[i].text))} for i in new],
            )  # fmt: skip
        stale = sorted(existing - set(ids))
        if stale:
            self.store.delete_ids(stale)
        self.stats["chunks_embedded"] += len(new)
        self.stats["chunks_removed"] += len(stale)
        return ids

    # ---------- one repository ----------

    @staticmethod
    def _changed(old: dict | None, repo) -> bool:
        if old is None or old.get("error") or old.get("indexed_pushed_at") != repo.pushed_at:
            return True
        return (old["description"], old["topics"], old["stars"], old["forks"], old["primary_language"]) != (redact(repo.description or "") or None, repo.topics, repo.stars, repo.forks, repo.primary_language)

    def _repo_entry(self, repo, owner_name: str) -> dict:
        languages = fetch_languages(self.client, repo.owner, repo.name)
        readme = fetch_readme(self.client, repo.owner, repo.name, self.settings.max_readme_bytes)
        if readme:
            readme.text = redact(readme.text)  # secrets and private contact details never enter the index
        entry = {
            "id": repo.id, "name": repo.name, "description": redact(repo.description or "") or None, "url": repo.url, "homepage": repo.homepage,
            "primary_language": repo.primary_language, "stars": repo.stars, "forks": repo.forks, "topics": repo.topics,
            "created_at": repo.created_at, "pushed_at": repo.pushed_at, "languages": percentages(languages),
            "has_readme": readme is not None, "readme_url": readme.url if readme else None,
            "readme_truncated": bool(readme and readme.truncated), "error": None,
        }  # fmt: skip
        parsed = parse_markdown(readme.text) if readme else None
        readme_evidence = from_readme(parsed) if parsed else []
        entry["evidence"] = readme_evidence + from_metadata(repo.description, repo.topics, entry["languages"])
        meta = {"repo_id": repo.id, "repo": repo.name, "url": repo.url, "doc_type": "repository_summary", "source": "github"}
        summary = repository_summary(entry, owner_name, parsed, readme_evidence)
        self._index(f"repo:{repo.id}:summary", chunk_plain(summary, repo.name, entry["description"], "Repository summary", self.cfg), meta)
        readme_key = f"repo:{repo.id}:readme"
        if readme and parsed:
            self._index(readme_key, chunk_markdown(parsed, repo.name, entry["description"], readme.path, self.cfg), {**meta, "doc_type": "repository_readme", "url": readme.url or repo.url})
        else:
            self._index(readme_key, [], meta)  # a README that disappeared leaves no chunks
        entry["indexed_pushed_at"] = repo.pushed_at
        return entry

    # ---------- the whole refresh ----------

    def run(self, force: bool = False) -> dict:
        owner = load_owner()
        if not owner or not owner.get("github_username"):
            raise GitHubError("No owner is configured yet. Run: python3 start.py")
        username, owner_name = owner["github_username"], owner.get("short_name") or owner["github_username"]
        previous = read_profile() or {}

        if previous and previous.get("owner", {}).get("github_username", "").lower() != username.lower():
            self.say(f"The owner changed to {username}: starting from an empty knowledge base.")
            self.store.reset()
            previous, force = {}, True
        if self.store.count() and (previous.get("embedding") or {}).get("schema") != INDEX_SCHEMA:
            self.say("The index format changed (every chunk now says which source it came from): rebuilding everything once.")
            self.store.reset()
            force = True
        old_print = (previous.get("embedding") or {}).get("fingerprint")
        if self.store.count() and old_print and old_print != self.embedder.fingerprint:
            self.say("The embedding model changed since the index was built: rebuilding everything.")
            self.store.reset()
            force = True
        if previous and self.store.count() == 0:
            force = True  # the vector folder was lost: rebuild it from GitHub

        self.say(f"Fetching the GitHub profile of {username}...")
        github = fetch_profile(self.client, username)
        self.say("Listing repositories...")
        repos, skipped = fetch_repositories(self.client, username, self.settings.max_repositories)
        excluded = self.settings.excluded_repositories
        repos = [r for r in repos if r.name.lower() not in excluded]  # this project itself, by default: it must know nothing about itself
        self.say(f"{len(repos)} own repositories ({skipped} forks/archived skipped).")
        old_entries = {r["id"]: r for r in previous.get("repositories", [])}
        indexed = self.store.repo_ids()  # an interrupted rebuild leaves entries whose text is not in the index

        entries = []
        for position, repo in enumerate(repos, start=1):
            old = old_entries.get(repo.id)
            if not force and repo.id in indexed and not self._changed(old, repo):
                entries.append(old)
                self.stats["repositories_unchanged"] += 1
                continue
            self.say(f"[{position}/{len(repos)}] {repo.name}")
            try:
                entries.append(self._repo_entry(repo, owner_name))
                self.stats["repositories_refreshed"] += 1
            except (GitHubError, EmbeddingError):
                # these affect every repository: stop instead of recording the same failure 12 times, but keep
                # what is done so the next run resumes where this one stopped
                done = {e["id"] for e in entries}
                self._save_partial(owner, github, entries + [o for i, o in old_entries.items() if i not in done], skipped)
                raise
            except Exception as error:  # noqa: BLE001 - one broken repository must not stop the rest
                log.exception("Repository %s failed", repo.name)
                self.stats["repositories_failed"] += 1
                failed = old or {"id": repo.id, "name": repo.name, "description": redact(repo.description or "") or None, "url": repo.url, "homepage": repo.homepage,
                                 "primary_language": repo.primary_language, "stars": repo.stars, "forks": repo.forks, "topics": repo.topics,
                                 "created_at": repo.created_at, "pushed_at": repo.pushed_at, "languages": {}, "has_readme": False,
                                 "readme_url": None, "readme_truncated": False, "evidence": []}  # fmt: skip
                entries.append({**failed, "error": f"{type(error).__name__}: {error}"[:300]})

        present = {r.id for r in repos}
        # Based on what is really stored, not on the last profile.json, so nothing can be left behind.
        for gone in (self.store.repo_ids() | set(old_entries)) - present - {-1, LINKEDIN_REPO_ID}:
            self.store.delete_repository(gone)
            self.stats["repositories_removed"] += 1

        github.bio = redact(github.bio or "") or None
        profile_readme = self._profile_readme(username, github, previous, force)
        data = self._assemble(owner, github, entries, skipped, profile_readme)
        summary = profile_summary(owner | {"short_name": owner_name}, data["github"], data["stats"])
        self._index("profile:summary", chunk_plain(summary, None, None, "GitHub profile summary", self.cfg), {"repo_id": -1, "repo": "", "url": github.url, "doc_type": "profile_summary", "source": "github"})
        if profile_readme:
            parsed = parse_markdown(profile_readme["text"])
            self._index("profile:readme", chunk_markdown(parsed, None, None, "Profile README", self.cfg), {"repo_id": -1, "repo": "", "url": profile_readme["url"], "doc_type": "profile_readme", "source": "github"})
        else:
            self._index("profile:readme", [], {"repo_id": -1, "source": "github"})
        profile_readme_out = {"present": bool(profile_readme), "url": profile_readme["url"] if profile_readme else None}
        data["profile_readme"] = profile_readme_out | ({"sha": profile_readme["sha"]} if profile_readme else {})
        data["embedding"] = {"fingerprint": self.embedder.fingerprint, "schema": INDEX_SCHEMA}
        linkedin = self._linkedin(owner, previous, force)
        if linkedin:
            data["linkedin"] = linkedin
        data["last_refreshed_at"] = now_iso()
        write_profile(data)  # a complete refresh: no "partial" flag
        if linkedin:
            self._report(data)
        return self.stats

    # ---------- LinkedIn (a PDF the owner saved; imported when new or changed) ----------

    def _linkedin(self, owner: dict, previous: dict, force: bool) -> dict | None:
        path = (owner.get("linkedin_pdf") or "").strip()
        if not path:
            if self.store.ids_for_repo(LINKEDIN_REPO_ID):
                self.store.delete_ids(sorted(self.store.ids_for_repo(LINKEDIN_REPO_ID)))
            return None
        file = Path(path).expanduser()
        old = previous.get("linkedin")
        if not file.is_file():
            self.say(f"LinkedIn PDF not found at {file}: keeping what was imported before." if old else f"LinkedIn PDF not found at {file}: skipping LinkedIn.")
            return old
        digest = hashlib.sha256(file.read_bytes()).hexdigest()
        if old and old.get("source_sha") == digest and old.get("parser") == PARSER_VERSION and not force and self.store.ids_for_repo(LINKEDIN_REPO_ID):
            return old
        self.say("Reading the LinkedIn PDF...")
        try:
            data = read_profile_pdf(file, owner.get("name") or "")
        except LinkedInError as error:
            self.say(f"LinkedIn: {error} Keeping what was imported before." if old else f"LinkedIn: {error}")
            return old
        # Other people's details inside the owner's own text are removed; the owner's contact block is kept as data only.
        for key in ("summary", "volunteer"):
            data[key] = redact(data[key])
        for group in ("experience", "projects"):
            for item in data[group]:
                item["description"] = redact(item["description"])
        data["source_sha"], data["imported_at"], data["source_file"], data["parser"] = digest, now_iso(), file.name, PARSER_VERSION
        self._index_linkedin(data, owner)
        return data

    def _index_linkedin(self, ln: dict, owner: dict) -> None:
        name = owner.get("short_name") or ln.get("name") or owner.get("github_username", "")
        meta = {"repo_id": LINKEDIN_REPO_ID, "repo": "", "url": owner.get("linkedin") or "", "source": "linkedin"}
        kept: list[str] = []

        def put(key: str, doc_type: str, text: str, label: str) -> None:
            if text.strip():
                kept.extend(self._index(key, chunk_plain(text, None, None, label, self.cfg), {**meta, "doc_type": doc_type}))
            else:
                self._index(key, [], {**meta, "doc_type": doc_type})

        about = [f"LinkedIn profile of {name}.", f"Name on LinkedIn: {ln.get('name')}" if ln.get("name") else "",
                 f"Headline on LinkedIn: {ln['headline']}" if ln.get("headline") else "", f"Location on LinkedIn: {ln['location']}" if ln.get("location") else "",
                 f"About (from LinkedIn): {ln['summary']}" if ln.get("summary") else ""]  # fmt: skip
        put("linkedin:about", "linkedin_about", "\n".join(l for l in about if l), "LinkedIn profile")
        for i, job in enumerate(ln.get("experience", [])):
            when = f"{job['start']} - {job['end']}" + (f" ({job['duration']})" if job.get("duration") else "")
            text = f"LinkedIn work experience: {job['title']} at {job['company']}, {when}." + (f" Location: {job['location']}." if job.get("location") else "") + (f" {job['description']}" if job.get("description") else "")
            put(f"linkedin:experience:{i}", "linkedin_experience", text, "LinkedIn experience")
        for i, edu in enumerate(ln.get("education", [])):
            put(f"linkedin:education:{i}", "linkedin_education", f"LinkedIn education: {edu['school']}. {edu['detail']}", "LinkedIn education")
        for i, project in enumerate(ln.get("projects", [])):
            put(f"linkedin:project:{i}", "linkedin_project", f"LinkedIn project: {project['title']} ({project['start']} - {project['end']}). {project['description']}", "LinkedIn project")
        extras = []
        if ln.get("certifications"):
            extras.append("Certifications on LinkedIn: " + "; ".join(ln["certifications"]))
        if ln.get("languages"):
            extras.append("Languages on LinkedIn: " + "; ".join(ln["languages"]))
        if ln.get("honors"):
            extras.append("Honors and awards on LinkedIn: " + "; ".join(ln["honors"]))
        put("linkedin:other", "linkedin_other", "\n".join(extras), "LinkedIn certifications and languages")
        put("linkedin:skills", "linkedin_skills", "Skills listed on LinkedIn: " + ", ".join(s["name"] for s in ln.get("skills", [])) if ln.get("skills") else "", "LinkedIn skills")
        stale = sorted(self.store.ids_for_repo(LINKEDIN_REPO_ID) - set(kept))  # entries that are gone from the new PDF
        if stale:
            self.store.delete_ids(stale)
            self.stats["chunks_removed"] += len(stale)

    def _report(self, data: dict) -> None:
        ln = data["linkedin"]
        self.say(f"LinkedIn: read {len(ln['experience'])} jobs, {len(ln['education'])} schools, {len(ln['top_skills'])} top skills, "
                 f"{len(ln['certifications'])} certifications, {len(ln['projects'])} projects.")  # fmt: skip
        if not ln.get("name"):
            self.say("LinkedIn: could not find the name and headline in the PDF; check that the PDF is yours.")
        for diff in differences(data):
            self.say(f"LinkedIn and GitHub differ on {diff['field']}: LinkedIn says \"{diff['linkedin']}\", GitHub says \"{diff['github']}\". Visitors will see both.")

    def _save_partial(self, owner: dict, github, entries: list[dict], skipped: int) -> None:
        data = self._assemble(owner, github, entries, skipped, None)
        data["profile_readme"] = {"present": False, "url": None}
        data["embedding"] = {"fingerprint": self.embedder.fingerprint, "schema": INDEX_SCHEMA}
        if previous_linkedin := (read_profile() or {}).get("linkedin"):
            data["linkedin"] = previous_linkedin
        data["partial"] = True
        data["last_refreshed_at"] = now_iso()
        write_profile(data)

    def _profile_readme(self, username: str, github, previous: dict, force: bool) -> dict | None:
        readme: Readme | None = fetch_profile_readme(self.client, username, self.settings.max_readme_bytes)
        return {"text": redact(readme.text), "sha": readme.sha, "url": readme.url} if readme else None

    @staticmethod
    def _assemble(owner: dict, github, entries: list[dict], skipped: int, profile_readme: dict | None) -> dict:
        language_weight: dict[str, float] = {}
        for entry in entries:
            for language, pct in entry["languages"].items():
                language_weight[language] = language_weight.get(language, 0) + pct
        total = sum(language_weight.values()) or 1
        top_languages = [f"{k} ({100 * v / total:.0f}%)" for k, v in sorted(language_weight.items(), key=lambda kv: -kv[1])[:5]]
        starred = sorted((e for e in entries if e["stars"]), key=lambda e: -e["stars"])[:5]
        skills: dict[str, dict] = {}
        rank = {"mentioned": 1, "declared": 2, "described_as_used": 3}
        for entry in entries:
            for item in entry.get("evidence", []):
                skill = skills.setdefault(item["skill"], {"name": item["skill"], "category": item["category"], "level": "mentioned", "repositories": []})
                if rank[item["level"]] > rank[skill["level"]]:
                    skill["level"] = item["level"]
                if entry["name"] not in skill["repositories"]:
                    skill["repositories"].append(entry["name"])
        return {
            "owner": {"name": owner.get("name"), "short_name": owner.get("short_name"), "pronoun": owner.get("pronoun"),
                      "github_username": owner["github_username"], "linkedin": owner.get("linkedin")},
            "github": {"username": github.username, "name": github.name, "bio": github.bio, "company": github.company,
                       "location": github.location, "website": github.website, "avatar_url": github.avatar_url, "url": github.url,
                       "followers": github.followers, "following": github.following, "created_at": github.created_at,
                       "organizations": github.organizations, "email": github.email},
            "stats": {"repositories": len(entries), "skipped_forks_or_archived": skipped, "top_languages": top_languages,
                      "top_repositories": [f"{e['name']} ({e['stars']} stars)" for e in starred],
                      "total_stars": sum(e["stars"] for e in entries)},
            "repositories": entries,
            "skills": sorted(skills.values(), key=lambda s: (-rank[s["level"]], -len(s["repositories"]), s["name"])),
        }  # fmt: skip
