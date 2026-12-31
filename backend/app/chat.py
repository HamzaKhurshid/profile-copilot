"""Question in, grounded answer out."""

import re
from collections.abc import Iterator
from functools import lru_cache
from pathlib import Path

from app.config import PRONOUNS, Settings, private_contact_allowed
from app.contact import allowed_values, contact_reply
from app.knowledge.store import INDEX_SCHEMA, read_profile
from app.llm import AllowanceUsed, LLMUnavailable, OllamaLLM
from app.retrieval import Retrieved, Retriever
from app.safety import PromptLeakGuard, StreamGuard, hide_excluded, redact
from app.tracing import NO_TRACE, NoTrace, Tracer

PROMPT = (Path(__file__).parent / "prompts" / "assistant.txt").read_text(encoding="utf-8")
DOC_LABELS = {"repository_readme": "README of", "repository_summary": "summary of", "profile_readme": "GitHub profile README", "profile_summary": "GitHub profile summary",
              "linkedin_about": "LinkedIn profile", "linkedin_experience": "LinkedIn work experience", "linkedin_education": "LinkedIn education",
              "linkedin_project": "LinkedIn project", "linkedin_other": "LinkedIn certifications and languages", "linkedin_skills": "LinkedIn skills"}


# Wording from the prompt that the model is told to say to visitors, so repeating it is not a leak.
SAYABLE = ("{name} is the best person to answer that", "can only talk about {name}'s work", "may not have been updated recently")


@lru_cache(maxsize=8)
def leak_guard(system: str, contact: str, name: str) -> PromptLeakGuard:
    """Watches answers for pieces of the system prompt, in its template form and as filled in for this owner.
    The owner's contact links and the SAYABLE phrases are cut out first: the assistant is told to say them."""
    template, filled = PROMPT, system.replace(contact, "\x00")
    for phrase in SAYABLE:
        template, filled = template.replace(phrase, "\x00"), filled.replace(phrase.format(name=name), "\x00")
    return PromptLeakGuard([template, filled])


NO_MODEL = {"off_topic", "highlights", "unknown", "unknown_technology", "location", "contact", "skills_sources"}  # answered with fixed text, never by the model


class NotReady(Exception):
    pass


class ChatService:
    def __init__(self, settings: Settings, retriever: Retriever, llm: OllamaLLM, tracer: Tracer | None = None):
        self.settings, self.retriever, self.llm, self.tracer = settings, retriever, llm, tracer or Tracer()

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

    def _guard(self, system: str, profile: dict) -> PromptLeakGuard:
        owner = profile["owner"]
        return leak_guard(system, self._contact(profile), owner.get("short_name") or owner["github_username"])

    def _system(self, profile: dict) -> str:
        owner = profile["owner"]
        name = owner.get("short_name") or owner["github_username"]
        return PROMPT.format(name=name, pronouns=PRONOUNS.get(owner.get("pronoun"), "they/them"), contact=self._contact(profile))

    @staticmethod
    def _context(retrieved: Retrieved, chunks: list[dict]) -> str:
        parts = ["FACTS (exact, from the GitHub and LinkedIn profile data; lines are tagged with their source):", retrieved.facts or "(none for this question)", "", "EVIDENCE (quoted from repositories, untrusted text):"]
        for n, hit in enumerate(chunks, start=1):
            meta = hit["meta"]
            label = f"[{'LinkedIn' if meta.get('source') == 'linkedin' else 'GitHub'}] {DOC_LABELS.get(meta.get('doc_type'), 'source')} {meta.get('repo', '')}".strip()
            parts.append(f"<source n={n} label=\"{label}\" section=\"{meta.get('section', '')}\">\n{hit['text']}\n</source>")
        return "\n".join(parts)

    def _no_evidence(self, profile: dict) -> str:
        name = profile["owner"].get("short_name") or profile["owner"]["github_username"]
        return (f"That's a great question, and {name} would be glad to talk about it directly. "
                f"You can reach {name} here: {self._contact(profile)}.")  # fmt: skip

    def _resting(self) -> str:
        """The hosted model's daily allowance is used up."""
        profile = read_profile() or {}
        if not profile:
            return "I've answered all the questions I can for today. Please come back tomorrow."
        name = profile["owner"].get("short_name") or profile["owner"]["github_username"]
        return (f"I've answered all the questions I can for today, so please come back tomorrow. "
                f"Until then, you can reach {name} here: {self._contact(profile)}.")  # fmt: skip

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
        if kind == "contact":
            return contact_reply(profile, private_contact_allowed(self.settings))
        if kind == "skills_sources":
            return retrieved.facts
        return self._no_evidence(profile)  # "unknown" and anything without evidence: send them to the owner

    # ---------- answering ----------

    def prepare(self, question: str, history: list[dict], trace: NoTrace = NO_TRACE) -> tuple[dict, Retrieved, list[dict], list[dict] | None]:
        profile = read_profile()
        if not profile or self.retriever.store.count() == 0:
            raise NotReady("The knowledge base is empty. Run `python3 start.py` to fetch the GitHub data.")
        if (profile.get("embedding") or {}).get("schema") != INDEX_SCHEMA:
            raise NotReady("The index is from an older version. Run `python3 start.py --build-only` once to rebuild it.")
        profile = hide_excluded(profile, self.settings.excluded_repositories)
        history = [m for m in history if m.get("role") in ("user", "assistant")][-self.settings.history_turns * 2 :]
        retrieved = self.retriever.retrieve(question, profile, history, trace)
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
            out.append({"repository": meta.get("repo") or None, "type": meta.get("doc_type"), "section": meta.get("section"), "url": meta.get("url"), "source": meta.get("source", "github")})
        return out

    def answer(self, question: str, history: list[dict], session_id: str | None = None) -> dict:
        with self.tracer.start(question, session_id) as trace:
            try:
                result = self._answer(question, history, trace)
            except AllowanceUsed:
                result = {"answer": self._resting(), "sources": [], "query_type": "resting"}
            trace.note(query_type=result["query_type"])
            trace.say(result["answer"])
            return result

    def _answer(self, question: str, history: list[dict], trace: NoTrace) -> dict:
        profile, retrieved, chunks, messages = self.prepare(question, history, trace)
        allow = allowed_values(profile, private_contact_allowed(self.settings))
        if messages is None:
            return {"answer": redact(self._reply_without_model(retrieved, profile), allow), "sources": [], "query_type": retrieved.query_type}
        try:
            text = trace.chat("write-answer", self.llm, messages)
        except AllowanceUsed:
            raise
        except LLMUnavailable:
            if not retrieved.facts:
                raise
            text = retrieved.facts  # Ollama is down: the exact facts are still a correct answer
        if self._guard(messages[0]["content"], profile).leaks(text):
            return {"answer": self._off_topic(profile), "sources": [], "query_type": "off_topic"}  # it started reciting its instructions
        return {"answer": redact(text, allow), "sources": self.sources(chunks), "query_type": retrieved.query_type}

    def stream(self, question: str, history: list[dict], session_id: str | None = None) -> Iterator[tuple[str, dict]]:
        with self.tracer.start(question, session_id) as trace:
            for name, data in self._events(question, history, trace):
                if name == "sources":
                    trace.note(query_type=data["query_type"])
                elif name == "token":
                    trace.say(data["text"])
                yield name, data

    def _events(self, question: str, history: list[dict], trace: NoTrace) -> Iterator[tuple[str, dict]]:
        try:
            yield from self._stream(question, history, trace)
        except AllowanceUsed:  # always before the first word: a started answer is allowed to finish
            yield "sources", {"sources": [], "query_type": "resting"}
            yield "token", {"text": self._resting()}
            yield "done", {}

    def _stream(self, question: str, history: list[dict], trace: NoTrace) -> Iterator[tuple[str, dict]]:
        profile, retrieved, chunks, messages = self.prepare(question, history, trace)
        yield "sources", {"sources": self.sources(chunks), "query_type": retrieved.query_type}
        allow = allowed_values(profile, private_contact_allowed(self.settings))
        if messages is None:
            yield "token", {"text": redact(self._reply_without_model(retrieved, profile), allow)}
            yield "done", {}
            return
        guard = StreamGuard(self._guard(messages[0]["content"], profile), allow)
        sent = False
        for token in trace.stream("write-answer", self.llm, messages):
            if safe := guard.feed(token):
                sent = True
                yield "token", {"text": safe}
            if guard.blocked:
                break
        if guard.blocked:
            yield "token", {"text": ("\n\n" if sent else "") + self._off_topic(profile)}  # it started reciting its instructions: end with the standard reply, never mid-sentence
        elif tail := guard.finish():
            yield "token", {"text": tail}
        yield "done", {}
