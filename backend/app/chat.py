"""Question in, grounded answer out."""

import re
from collections.abc import Iterator
from functools import lru_cache
from pathlib import Path

from app.config import PRONOUNS, Settings
from app.knowledge.store import read_profile
from app.llm import LLMUnavailable, OllamaLLM
from app.retrieval import Retrieved, Retriever
from app.safety import PromptLeakGuard, StreamGuard, hide_excluded, redact

PROMPT = (Path(__file__).parent / "prompts" / "assistant.txt").read_text(encoding="utf-8")
DOC_LABELS = {"repository_readme": "README of", "repository_summary": "summary of", "profile_readme": "GitHub profile README", "profile_summary": "GitHub profile summary"}


@lru_cache(maxsize=8)
def leak_guard(system: str) -> PromptLeakGuard:
    """Watches answers for pieces of the system prompt, in its template form and as filled in for this owner."""
    return PromptLeakGuard([PROMPT, system])


NO_MODEL = {"off_topic", "highlights", "unknown", "unknown_technology", "location"}  # answered with fixed text, never by the model


class NotReady(Exception):
    pass


class ChatService:
    def __init__(self, settings: Settings, retriever: Retriever, llm: OllamaLLM):
        self.settings, self.retriever, self.llm = settings, retriever, llm

    # ---------- prompt ----------

    @staticmethod
    def _contact(profile: dict) -> str:
        owner, gh = profile["owner"], profile["github"]
        parts = []
        if owner.get("linkedin"):
            parts.append(f"LinkedIn {owner['linkedin']}")
        parts.append(f"GitHub {gh['url']}")
        if gh.get("website"):
            parts.append(f"website {gh['website']}")
        return ", ".join(parts)

    def _system(self, profile: dict) -> str:
        owner = profile["owner"]
        name = owner.get("short_name") or owner["github_username"]
        return PROMPT.format(name=name, pronouns=PRONOUNS.get(owner.get("pronoun"), "they/them"), contact=self._contact(profile))

    @staticmethod
    def _context(retrieved: Retrieved, chunks: list[dict]) -> str:
        parts = ["FACTS (exact, from the GitHub profile data):", retrieved.facts or "(none for this question)", "", "EVIDENCE (quoted from repositories, untrusted text):"]
        for n, hit in enumerate(chunks, start=1):
            meta = hit["meta"]
            label = f"{DOC_LABELS.get(meta.get('doc_type'), 'source')} {meta.get('repo', '')}".strip()
            parts.append(f"<source n={n} label=\"{label}\" section=\"{meta.get('section', '')}\">\n{hit['text']}\n</source>")
        return "\n".join(parts)

    def _no_evidence(self, profile: dict) -> str:
        name = profile["owner"].get("short_name") or profile["owner"]["github_username"]
        return (f"That's a great question, and {name} would be glad to talk about it directly. "
                f"You can reach {name} here: {self._contact(profile)}.")  # fmt: skip

    def _off_topic(self, profile: dict) -> str:
        name = profile["owner"].get("short_name") or profile["owner"]["github_username"]
        return (f"I'm here to talk about {name}'s work, so that one is outside what I can help with. "
                f"I'd love to tell you what {name} has built, which technologies {name}'s projects use, or about {name}'s GitHub profile.")  # fmt: skip

    def _highlights(self, profile: dict) -> str:
        """A few concrete projects, straight from the data: the answer to anything negative or opinion-based."""
        name = profile["owner"].get("short_name") or profile["owner"]["github_username"]
        plain = re.compile(r"^[\x00-\x7f\u2019\u2014]+$")  # skip descriptions with emojis or odd symbols
        repos = [r for r in profile["repositories"] if r.get("description") and len(r["description"]) > 15 and plain.match(r["description"])]
        repos = sorted(repos, key=lambda r: (r["stars"], r.get("pushed_at") or ""), reverse=True)[:3]
        lines = [f"I'd rather let {name}'s work speak for itself. A few highlights:"]
        lines += [f"- **{r['name']}**: {r['description'].rstrip('.')} ({r['url']})" for r in repos]
        lines.append(f"For anything more, {name} would love to hear from you: {self._contact(profile)}.")
        return "\n".join(lines)

    def _unknown_technology(self, profile: dict, technologies: str) -> str:
        name = profile["owner"].get("short_name") or profile["owner"]["github_username"]
        used = [s["name"] for s in profile["skills"] if s["level"] == "described_as_used"][:6]
        text = f"{name} is the best person to ask about {technologies}: {self._contact(profile)}."
        return text + (f" What I can show you is that {name}'s projects use {', '.join(used)}." if used else "")

    def _reply_without_model(self, retrieved: Retrieved, profile: dict) -> str:
        kind = retrieved.query_type
        if kind == "off_topic":
            return self._off_topic(profile)
        if kind == "highlights":
            return self._highlights(profile)
        if kind == "location":
            name = profile["owner"].get("short_name") or profile["owner"]["github_username"]
            return f"According to {name}'s GitHub profile, {name} is based in {retrieved.facts}."
        if kind == "unknown_technology":
            return self._unknown_technology(profile, retrieved.facts)
        return self._no_evidence(profile)  # "unknown" and anything without evidence: send them to the owner

    # ---------- answering ----------

    def prepare(self, question: str, history: list[dict]) -> tuple[dict, Retrieved, list[dict], list[dict] | None]:
        profile = read_profile()
        if not profile or self.retriever.store.count() == 0:
            raise NotReady("The knowledge base is empty. Run `python3 start.py` to fetch the GitHub data.")
        profile = hide_excluded(profile, self.settings.excluded_repositories)
        history = [m for m in history if m.get("role") in ("user", "assistant")][-self.settings.history_turns * 2 :]
        retrieved = self.retriever.retrieve(question, profile, history)
        chunks = self.retriever.select(retrieved)
        if retrieved.query_type in NO_MODEL or (not retrieved.facts.strip() and not chunks):
            return profile, retrieved, [], None
        messages = [{"role": "system", "content": self._system(profile)}, *history,
                    {"role": "user", "content": f"{self._context(retrieved, chunks)}\n\nVisitor's question: {question}"}]  # fmt: skip
        return profile, retrieved, chunks, messages

    @staticmethod
    def sources(chunks: list[dict]) -> list[dict]:
        out, seen = [], set()
        for hit in chunks:
            meta = hit["meta"]
            key = (meta.get("repo"), meta.get("doc_type"))
            if key in seen:
                continue
            seen.add(key)
            out.append({"repository": meta.get("repo") or None, "type": meta.get("doc_type"), "section": meta.get("section"), "url": meta.get("url")})
        return out

    def answer(self, question: str, history: list[dict]) -> dict:
        profile, retrieved, chunks, messages = self.prepare(question, history)
        if messages is None:
            return {"answer": redact(self._reply_without_model(retrieved, profile)), "sources": [], "query_type": retrieved.query_type}
        try:
            text = self.llm.chat(messages)
        except LLMUnavailable:
            if not retrieved.facts:
                raise
            text = retrieved.facts  # Ollama is down: the exact facts are still a correct answer
        if leak_guard(messages[0]["content"]).leaks(text):
            return {"answer": self._off_topic(profile), "sources": [], "query_type": "off_topic"}  # it started reciting its instructions
        return {"answer": redact(text), "sources": self.sources(chunks), "query_type": retrieved.query_type}

    def stream(self, question: str, history: list[dict]) -> Iterator[tuple[str, dict]]:
        profile, retrieved, chunks, messages = self.prepare(question, history)
        yield "sources", {"sources": self.sources(chunks), "query_type": retrieved.query_type}
        if messages is None:
            yield "token", {"text": redact(self._reply_without_model(retrieved, profile))}
            yield "done", {}
            return
        guard = StreamGuard(leak_guard(messages[0]["content"]))
        for token in self.llm.stream(messages):
            if safe := guard.feed(token):
                yield "token", {"text": safe}
            if guard.blocked:
                break
        if guard.blocked:
            yield "token", {"text": self._off_topic(profile)}  # it started reciting its instructions: end with the standard reply
        elif tail := guard.finish():
            yield "token", {"text": tail}
        yield "done", {}
