"""Hybrid retrieval: exact facts from data/profile.json plus meaning-based and exact-name search in ChromaDB."""

import re
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from app.config import Settings
from app.knowledge.markdown import count_tokens
from app.linkedin.compare import current_employer, differences, sentence
from app.knowledge.technologies import find_technology, technologies_in_question
from app.safety import asks_about_assistant, mentions_excluded
from app.tracing import NO_TRACE, NoTrace

if TYPE_CHECKING:  # the hosted version has neither library installed
    from app.embeddings import Embedder
    from app.vectors import VectorStore

TYPES = ("profile", "statistics", "repository", "project_discovery", "technology_skills", "career", "contact", "general", "off_topic")
STAT = re.compile(r"\bhow many\b|\bnumber of\b|\bcount\b|\btotal\b|\bmost (starred|popular)\b|\bstars?\b|\bfollowers?\b|\bfollowing\b|\blanguages? (does|do|is|are)\b|\bmain language|\bmost used language|\bstatistics?\b|\bstats\b", re.I)
PROFILE = re.compile(r"\bwho (is|are)\b|\babout (him|her|them|you)\b|\bbackground\b|\bbio\b|\blocation\b|\bwhere (is|does|do)\b.*\b(live|based|work)|\bcompany\b|\blinkedin\b|\bcontact\b|\bintroduce\b|\btell me about\b|\bsummary\b|\borgani[sz]ations?\b", re.I)
DISCOVERY = re.compile(r"\bprojects?\b|\bbuilt\b|\bbuilt\b|\bworked on\b|\bportfolio\b|\bapps?\b|\brepos?(itories)?\b|\bshowcase\b|\bexamples?\b|\bwhat (has|have|did)\b", re.I)
SKILLS = re.compile(r"\bskills?\b|\btech( stack)?\b|\btechnolog(y|ies)\b|\bframeworks?\b|\bexperience (with|in)\b|\bknow\b|\buse[sd]?\b|\bfamiliar\b|\bstack\b|\bdoes .* (use|know)\b", re.I)
# "write me a function", "give me code for ...", "tell me a joke": requests for output, not questions about the developer.
TASK_REQUEST = re.compile(
    r"^\s*(please\s+)?(can|could|would)?\s*(you\s+)?(write|give me|generate|create|make|show me|build|code|implement|solve|translate|draft|compose|tell me a)\b.{0,60}\b"
    r"(function|code|program|script|snippet|algorithm|regex|sql|query|class|method|poem|essay|story|joke|song|email|letter|summary of|translation|recipe|quiz)\b",
    re.I,
)
# Questions where a model would improvise. They get fixed, positive replies built only from the data.
NEGATIVE = re.compile(
    r"\b(weakness(es)?|shortcomings?|flaws?|downsides?|drawbacks?|limitations?|bad at|not good|worst|abandoned|unmaintained|"
    r"dead projects?|failed|failures?|unfinished|incomplete|criticis\w*|complain\w*|mistakes?|no stars|zero stars|unpopular|"
    r"lacks?|lacking|poorly|struggles?|red flags?)\b",
    re.I,
)
OPINION = re.compile(
    r"\b(is|are)\s+(he|she|they)\b.{0,40}\b(good|great|best|skilled|talented|senior|junior|experienced|expert|worth|qualified|better)\b|"
    r"\b(how good|how skilled|how experienced|rate (him|her|them)|worth hiring|should i hire|why (hire|should))\b",
    re.I,
)
PERSONAL = re.compile(
    r"\b(salary|salaries|compensation|hourly rate|day rate|rates?|price|availab(le|ility)|notice period|visa|marital|married|"
    r"how old|\bage\b|religion|politic\w*|home address|relocat\w*)\b",
    re.I,
)
# How to reach the developer: answered from the owner's own contact details (GitHub and LinkedIn), no model.
CONTACT = re.compile(
    r"\b(e-?mail|phone|mobile|cell(?:phone)?|whatsapp|linkedin|contact(?:\s+(?:details|info|information|number))?|get in touch|reach\s+(?:him|her|them|out)|"
    r"how\s+(?:can|do|could|should)\s+(?:i|we)\s+(?:reach|contact|get\s+(?:hold|in))|website|portfolio\s+site)\b",
    re.I,
)
LINKEDIN_WORD = re.compile(r"\blinked-?in\b", re.I)
TOP_SKILLS = re.compile(r"\btop\s+skills?\b", re.I)
# Career history, which LinkedIn adds to GitHub. "experience with Java" is a skills question, not this.
CAREER = re.compile(
    r"\b(work(?:ed|s|ing)?\s+(?:at|for|history|experience)|employ(?:er|ers|ment)|companies|career|jobs?|roles?|positions?|resume|cv|education|degrees?|universit\w*|college|"
    r"school|studied|graduat\w*|certif\w*|courses?|speaks?|fluent|years\s+of|how\s+long|since\s+when|previous(?:ly)?|currently|current\s+(?:role|job|position|employer|company)|"
    r"volunteer\w*|awards?|honou?rs?)\b|\bexperience\b(?!\s+(?:with|in|using)\b)|\blanguages?\b.{0,25}\b(?:speak|spoken|fluent)\b|\bwhere\b.{0,25}\bwork(?:ed|s|ing)?\b",
    re.I,
)
# General-knowledge questions that never mention the developer: "explain how decorators work", "how do I centre a div".
KNOWLEDGE_QUESTION = re.compile(r"^\s*(please\s+)?(explain|how (do|can|should|would|to|does|is|are)|what('s| is| are) (a|an|the (difference|meaning|purpose))|teach me|define|difference between|why (do|does|is|are) )\b", re.I)
ABOUT_DEVELOPER = re.compile(r"\b(he|his|him|she|her|hers|they|their|them|the developer|this developer)\b", re.I)
# Where the developer is from or lives. Only counts when the question is about the developer (see ABOUT_DEVELOPER):
# "the capital city of France" is not a question about them.
LOCATION = re.compile(r"\bwhere\b.{0,40}\b(from|located|live[sd]?|living|based|born|grew up)\b|\b(location|located|hometown|city|country)\b", re.I)
# Plain sums ("what is 2 + 2", "12*7?"): refused without calling the model.
ARITHMETIC = re.compile(r"^\s*(what('s| is)|calculate|compute|solve)?\s*[-+]?\d[\d\s.,]*([-+*/x\u00d7\u00f7^%]\s*[-+]?\d[\d\s.,]*)+\s*[=?]*\s*$", re.I)
# Words that only make sense as a follow-up to the previous answer ("what about the first one?", "and its stack?").
FOLLOW_UP = re.compile(r"\b(it|its|that|this|those|these|them|the (first|second|third|last|other|same|latter|former) ?(one)?|more|another|also|too|and|what about|how about)\b|^\s*(and|also|what about|how about)\b", re.I)
GRAPH = {"profile": PROFILE, "statistics": STAT, "technology_skills": SKILLS, "project_discovery": DISCOVERY}


@dataclass
class Retrieved:
    query_type: str
    facts: str
    hits: list[dict] = field(default_factory=list)
    best_score: float = 0.0
    keyword_hits: int = 0

    @property
    def has_evidence(self) -> bool:
        return bool(self.facts.strip()) or bool(self.hits)


def names_a_repo(question: str, repo_names: list[str]) -> bool:
    """True when the question contains a repository's exact name. A repository called "Python" or "React" does not
    count: that word is a technology, and a question like "explain Python decorators" is not about the repository."""
    lowered = question.lower()
    return any(len(n) > 2 and n.lower() in lowered and find_technology(n) is None for n in repo_names)


def named_repos(question: str, repo_names: list[str]) -> list[str]:
    """Repositories the question refers to: by full name, or by a word that identifies exactly one repository
    ("the Titanic one")."""
    lowered = question.lower()
    exact = [n for n in repo_names if len(n) > 2 and n.lower() in lowered]
    if exact:
        return exact
    words = set(re.findall(r"[a-z0-9]+", lowered))
    owners: dict[str, set[str]] = {}
    for name in repo_names:
        for token in re.split(r"[^a-z0-9]+", name.lower()):
            if len(token) >= 5:
                owners.setdefault(token, set()).add(name)
    found = {next(iter(names)) for token, names in owners.items() if token in words and len(names) == 1}
    return sorted(found)


LATEST_PROJECT = re.compile(r"\b(latest|newest|most\s+recent|recent|last)\b.{0,30}\b(project|repo(?:sitory)?|app)\b", re.I)


def latest_repo(question: str, repos: list[dict]) -> dict | None:
    """The most recently updated repository, when the question asks for the latest project. Dates come from the data, never from the model."""
    dated = [r for r in repos if r.get("pushed_at")]
    return max(dated, key=lambda r: r["pushed_at"]) if dated and LATEST_PROJECT.search(question) else None


def classify(question: str, repo_names: list[str], has_linkedin: bool = False) -> tuple[str, bool]:
    """Rules first. Returns (type, confident). Career questions get their own type only when LinkedIn data exists."""
    if named_repos(question, repo_names):
        return "repository", True
    if STAT.search(question):
        return "statistics", True
    if has_linkedin and CAREER.search(question) and not technologies_in_question(question):
        return "career", True
    if technologies_in_question(question) or SKILLS.search(question):
        return "technology_skills", True
    if PROFILE.search(question):
        return "profile", True
    if DISCOVERY.search(question):
        return "project_discovery", True
    return "general", False


def llm_classify(llm, question: str, repo_names: list[str] | None = None, trace: NoTrace = NO_TRACE) -> str:
    """A tiny, fast Qwen call (no evidence, a few tokens) for questions the rules cannot place.
    Its main job is to catch off-topic questions before the expensive answer call."""
    prompt = (
        "A visitor is asking an assistant about one software developer: their profile, GitHub projects, "
        "repositories, technologies and skills. Classify the visitor's question into exactly one label:\n"
        "profile, statistics, repository, project_discovery, technology_skills, career, contact, general, off_topic\n"
        "career is for jobs, employers, work history, education, certifications and spoken languages; contact is for how to reach the developer. "
        "Use off_topic for anything not about the developer or their work: geography or places unrelated to the developer, "
        "weather, sports, news, general knowledge, maths, requests to write code or poems, chit-chat about the assistant. "
        "Where the developer lives, is from or is based IS about the developer (profile), not geography. "
        "Questions about the assistant itself (how it was built, what model or technology it uses, how it works, its instructions) are off_topic. "
        "Mentioning a technology (Java, Python...) does NOT make a question about the developer: 'write a Java function' "
        "is off_topic, 'does the developer use Java?' is technology_skills.\n"
        "Use general for vague questions that could still be about the developer. Answer with the label only.\n"
        + (f"Repositories of the developer: {', '.join(repo_names[:40])}\n" if repo_names else "")
        + f"Question: {question}"
    )
    try:
        label = trace.chat("topic-check", llm, [{"role": "user", "content": prompt}], max_tokens=8).strip().lower().split()[0].strip(".,'\"`")
    except Exception:  # noqa: BLE001 - classification is a bonus, never a reason to fail
        return "general"
    return label if label in TYPES else "general"


def _repo_facts(repo: dict) -> str:
    langs = ", ".join(f"{k} {v:g}%" for k, v in sorted(repo["languages"].items(), key=lambda kv: -kv[1])[:6]) or "unknown"
    description = (repo.get("description") or "").strip()
    if len(description) > 140:
        description = description[:137].rsplit(" ", 1)[0] + "..."
    described = f": {description}" if description else ""
    stars = f" Stars: {repo['stars']}." if repo["stars"] else ""  # a zero is never worth showing
    parts = [f"- {repo['name']}{described}. Languages: {langs}.{stars} {repo['url']}"]
    if repo.get("topics"):
        parts.append(f"  Topics: {', '.join(repo['topics'])}")
    return "\n".join(parts)


LEVEL_WORDS = {"described_as_used": "described as used in", "declared": "listed as a requirement in", "mentioned": "mentioned in"}


def _asked_technologies(question: str) -> set[str]:
    return {(find_technology(w).name if find_technology(w) else w) for w in technologies_in_question(question)}


def skill_sources_reply(question: str, profile: dict) -> str | None:
    """Skill questions where LinkedIn has something to say: a fixed answer that names each source (no model).
    None when LinkedIn adds nothing, so the normal GitHub path runs."""
    ln = profile.get("linkedin")
    names = _asked_technologies(question)
    if not ln or not names:
        return None
    on_linkedin = {s["name"]: s["how"] for s in ln.get("skills", [])}
    on_github = {s["name"]: s for s in profile.get("skills", [])}
    if not any(n in on_linkedin for n in names) or any(n not in on_linkedin and n not in on_github for n in names):
        return None
    who = profile["owner"].get("short_name") or profile["github"]["username"]
    parts = []
    for n in sorted(names):
        github = f"On GitHub, {n} is {LEVEL_WORDS[on_github[n]['level']]}: {', '.join(on_github[n]['repositories'][:3])}." if n in on_github else ""
        if n in on_linkedin:
            listed = on_linkedin[n] == "top_skills"
            if github:
                parts.append(f"{github} On LinkedIn, {who} has also listed {n}." if listed else f"{github} On LinkedIn, {who}'s experience descriptions also mention {n}.")
            else:
                parts.append(f"{who} has listed {n} on LinkedIn." if listed else f"{who}'s LinkedIn experience descriptions mention {n}.")
        else:
            parts.append(github)
    return " ".join(parts)


def linkedin_skills_reply(question: str, profile: dict) -> str | None:
    """"His top skills?" or "the skills on his LinkedIn": listed straight from the data, so the model cannot pass other
    technologies off as LinkedIn's top skills. None when the question is not one of these."""
    ln = profile.get("linkedin")
    named = bool(LINKEDIN_WORD.search(question))
    if not ln or _asked_technologies(question) or not (TOP_SKILLS.search(question) or (named and SKILLS.search(question))):
        return None
    who = profile["owner"].get("short_name") or profile["github"]["username"]
    top = ln.get("top_skills", [])
    described = [s["name"] for s in ln.get("skills", []) if s["how"] == "described"]
    lines = [f"On LinkedIn, {who}'s top skills are:", *[f"- {s}" for s in top]] if top else []
    if described and (named or not top):
        lines.append(f"{who}'s LinkedIn experience descriptions also mention: {', '.join(described)}.")
    github = [s["name"] for s in profile.get("skills", []) if s["level"] == "described_as_used"][:10]
    if github and not named:
        lines.append(f"On GitHub, {who}'s repositories are described as using: {', '.join(github)}.")
    return "\n".join(lines) or None


def _contact_hint(profile: dict) -> str:
    links = [f"LinkedIn {profile['owner']['linkedin']}"] if profile["owner"].get("linkedin") else []
    links.append(f"GitHub {profile['github']['url']}")
    return " (" + ", ".join(links) + ")"


def _difference_facts(profile: dict) -> list[str]:
    return [f"CONFLICT: {sentence(d, _contact_hint(profile))}" for d in differences(profile)]


def _linkedin_profile_facts(ln: dict) -> list[str]:
    out = []
    for label, key in (("Headline", "headline"), ("Location", "location")):
        if ln.get(key):
            out.append(f"[LinkedIn] {label}: {ln[key]}")
    if current_employer(ln):
        out.append(f"[LinkedIn] Current employer: {current_employer(ln)}")
    return out


def _linkedin_career_facts(ln: dict) -> list[str]:
    out = _linkedin_profile_facts(ln)
    if ln.get("summary"):
        out.append(f"[LinkedIn] About: {ln['summary'][:600]}")
    if ln.get("experience"):
        out.append("[LinkedIn] Work experience (most recent first):")
        for job in ln["experience"][:8]:
            detail = f" {job['description'][:260]}" if job.get("description") else ""
            out.append(f"- {job['title']} at {job['company']} ({job['start']} - {job['end']}).{detail}")
    for label, key in (("Education", "education"),):
        if ln.get(key):
            out.append(f"[LinkedIn] {label}: " + "; ".join(f"{e['school']} ({e['detail']})" for e in ln[key][:4]))
    for label, key in (("Certifications", "certifications"), ("Languages spoken", "languages"), ("Honors and awards", "honors")):
        if ln.get(key):
            out.append(f"[LinkedIn] {label}: " + "; ".join(ln[key][:8]))
    if ln.get("projects"):
        out.append("[LinkedIn] Projects: " + "; ".join(p["title"] for p in ln["projects"][:6]))
    return out


def build_facts(query_type: str, question: str, profile: dict) -> str:
    owner, gh, stats, repos = profile["owner"], profile["github"], profile["stats"], profile["repositories"]
    ln = profile.get("linkedin")
    name = owner.get("short_name") or gh["username"]
    lowered = question.lower()
    links = [f"GitHub: {gh['url']}"] + ([f"LinkedIn: {owner['linkedin']}"] if owner.get("linkedin") else [])
    lines: list[str] = []
    if newest := latest_repo(question, repos):
        return f"Latest project (the most recently updated repository): {_repo_facts(newest)}"
    if query_type == "profile":
        lines += [f"Name: {owner.get('name') or name}", *[f"{k}: {v}" for k, v in (("Bio", gh.get("bio")), ("Location", gh.get("location")), ("Company", gh.get("company")), ("Website", gh.get("website"))) if v]]
        lines += links + [f"Followers: {gh['followers']}. Following: {gh['following']}."]
        if gh.get("organizations"):
            lines.append("Organizations: " + ", ".join(o["name"] for o in gh["organizations"]))
        if ln:
            lines = [f"[GitHub] {l}" for l in lines] + _linkedin_profile_facts(ln) + _difference_facts(profile)
    elif query_type == "career":
        github = [f"[GitHub] {k}: {v}" for k, v in (("Bio", gh.get("bio")), ("Company", gh.get("company")), ("Location", gh.get("location"))) if v]
        lines += (github if ln else [f"{k}: {v}" for k, v in (("Bio", gh.get("bio")), ("Company", gh.get("company")), ("Location", gh.get("location"))) if v])
        if ln:
            lines += _linkedin_career_facts(ln) + _difference_facts(profile)
    elif query_type == "statistics":
        lines += [f"Original repositories: {stats['repositories']} (forks and archived repositories are not counted)", f"Total stars: {stats['total_stars']}",
                  f"Followers: {gh['followers']}. Following: {gh['following']}.", "Main languages (share of code across repositories): " + ", ".join(stats["top_languages"])]  # fmt: skip
        if stats["top_repositories"]:
            lines.append("Most starred: " + ", ".join(stats["top_repositories"]))
    elif query_type == "repository":
        wanted = set(named_repos(question, [r["name"] for r in repos]))
        lines += [_repo_facts(r) for r in repos if r["name"] in wanted]
    elif query_type == "technology_skills":
        wanted = technologies_in_question(question)
        names = {find_technology(w).name for w in wanted if find_technology(w)} | set(wanted)
        tag = "[GitHub] " if ln else ""
        for skill in profile["skills"]:
            if skill["name"] in names:
                lines.append(f"{tag}- {skill['name']} ({skill['category']}): strongest evidence level '{skill['level']}'; appears in: {', '.join(skill['repositories'])}")
        listed = {s["name"]: s["how"] for s in (ln or {}).get("skills", [])}
        lines += [f"[LinkedIn] - {n}: listed on LinkedIn" + ("" if listed[n] == "top_skills" else " (mentioned in role descriptions)") for n in sorted(names) if n in listed]
        found = {s["name"] for s in profile["skills"]} | set(listed)
        absent = sorted(names - found)
        if absent and not (names & found):
            lines.append("UNKNOWN_TECHNOLOGY: " + ", ".join(absent))  # handled without the model, see Retriever.retrieve
        if not names:  # a general "what is the tech stack" question
            top = [s for s in profile["skills"] if s["level"] == "described_as_used"][:20]
            lines.append(f"{'[GitHub] ' if ln else ''}Technologies the repositories describe as used: " + ", ".join(f"{s['name']} ({len(s['repositories'])} repos)" for s in top))
            if ln and ln.get("top_skills"):
                lines.append("[LinkedIn] Top skills listed: " + ", ".join(ln["top_skills"]))
    elif query_type == "project_discovery":
        recent = sorted(repos, key=lambda r: (r["stars"], r.get("pushed_at") or ""), reverse=True)[:5]  # a short list, not every repository
        lines += [_repo_facts(r) for r in recent]
    if lines:
        lines.append("Evidence levels: described_as_used > declared (listed as a requirement) > mentioned. These come from READMEs and GitHub data, not from proof of experience.") if query_type == "technology_skills" else None
    return "\n".join(l for l in lines if l)


class Retriever:
    def __init__(self, settings: Settings, embedder: "Embedder", store: "VectorStore", llm=None):
        self.settings, self.embedder, self.store, self.llm = settings, embedder, store, llm

    @staticmethod
    def _asks_contact(question: str) -> bool:
        """"Skills on his LinkedIn" names LinkedIn as the source; only "his LinkedIn" on its own asks how to reach him."""
        if not CONTACT.search(question):
            return False
        rest = LINKEDIN_WORD.sub("", question)
        return bool(CONTACT.search(rest)) or not (SKILLS.search(rest) or CAREER.search(rest))

    def retrieve(self, question: str, profile: dict, history: list[dict] | None = None, trace: NoTrace = NO_TRACE) -> Retrieved:
        repo_names = [r["name"] for r in profile["repositories"]]
        owner_name = (profile["owner"].get("short_name") or "").lower()
        excluded = self.settings.excluded_repositories
        hidden = lambda hit: (hit["meta"].get("repo") or "").lower() in excluded  # noqa: E731 - chunks of excluded repositories
        if asks_about_assistant(question, owner_name) or mentions_excluded(question, excluded):
            return Retrieved("off_topic", "", [])  # the assistant never talks about itself, how it works or how it was built
        if (TASK_REQUEST.search(question) or ARITHMETIC.search(question)) and not names_a_repo(question, repo_names):
            return Retrieved("off_topic", "", [])
        about_owner = bool(ABOUT_DEVELOPER.search(question)) or bool(owner_name and owner_name in question.lower())
        if LOCATION.search(question) and about_owner and not names_a_repo(question, repo_names):
            location = ((profile.get("github") or {}).get("location") or "").strip()
            # Answered from the data, no model call. With no location on the GitHub profile, send them to the contact links.
            return Retrieved("location", location, []) if location else Retrieved("unknown", "", [])
        if self._asks_contact(question) and (about_owner or not KNOWLEDGE_QUESTION.search(question)) and not names_a_repo(question, repo_names):
            return Retrieved("contact", "", [])  # the owner's own contact details, listed from code
        if KNOWLEDGE_QUESTION.search(question) and not ABOUT_DEVELOPER.search(question) and not (owner_name and owner_name in question.lower()) and not names_a_repo(question, repo_names):
            return Retrieved("off_topic", "", [])
        if NEGATIVE.search(question) or OPINION.search(question):
            return Retrieved("highlights", "", [])
        if PERSONAL.search(question):
            return Retrieved("unknown", "", [])
        has_linkedin = bool(profile.get("linkedin"))
        query_type, confident = classify(question, repo_names, has_linkedin)
        about_the_person = query_type == "profile" and confident  # judged on what was typed, before any history is borrowed
        search_text = question
        if history and (len(question.split()) <= 6 or query_type == "general"):
            previous = next((m["content"] for m in reversed(history) if m["role"] == "user"), "")
            search_text = f"{previous} {question}".strip()  # a short follow-up borrows the previous question
            if not confident:
                query_type, confident = classify(search_text, repo_names, has_linkedin)
        if self.llm is not None:
            # A cheap check on EVERY question: naming a technology ("java") or a repository does not by itself
            # make a question about the developer.
            alone = llm_classify(self.llm, question, repo_names, trace)
            if alone == "off_topic" and not FOLLOW_UP.search(question) and not about_the_person:
                # Judged on what the visitor typed, NOT on the borrowed previous question: otherwise "what is
                # germany like?" asked after a project question looks like a project question.
                return Retrieved("off_topic", "", [])
            label = alone if search_text == question else llm_classify(self.llm, search_text, repo_names, trace)
            if label == "off_topic" and not about_the_person:
                return Retrieved("off_topic", "", [])  # no search, no evidence, no long prompt
            if not confident:
                query_type = label

        if query_type == "technology_skills" and (reply := linkedin_skills_reply(question, profile) or skill_sources_reply(search_text, profile)):
            return Retrieved("skills_sources", reply, [])  # LinkedIn has something to say: a fixed answer naming each source
        facts = build_facts(query_type, search_text, profile)
        where = None
        named = named_repos(search_text, repo_names)
        if not named and (newest := latest_repo(search_text, profile["repositories"])):
            named = [newest["name"]]
        if len(named) == 1:
            where = {"repo": named[0]}
        if "UNKNOWN_TECHNOLOGY:" in facts:
            absent = facts.split("UNKNOWN_TECHNOLOGY:")[1].split("\n")[0].strip()
            if not any(h for t in absent.split(",") for h in self.store.keyword(t.strip(), 3) if not hidden(h)):
                return Retrieved("unknown_technology", absent, [])
            facts = "\n".join(l for l in facts.split("\n") if not l.startswith("UNKNOWN_TECHNOLOGY:"))
        vector = trace.embed("embed-question", self.embedder, search_text)
        hits = [h for h in self.store.search(vector, 3 if query_type in ("project_discovery", "technology_skills") else self.settings.top_k, where) if not hidden(h)]
        seen = {h["id"] for h in hits}
        if query_type == "career" and has_linkedin:
            for hit in self.store.search(vector, 4, {"source": "linkedin"}):  # GitHub chunks must not crowd the career history out
                if hit["id"] not in seen:
                    seen.add(hit["id"])
                    hits.append(hit)
        terms = [t for t in technologies_in_question(search_text)] + named
        keyword = 0
        for term in terms:
            for hit in (h for h in self.store.keyword(term, 3) if not hidden(h)):
                keyword += 1
                if hit["id"] not in seen:
                    seen.add(hit["id"])
                    hit["score"] = 0.45  # found by exact name only: a middling baseline
                    hits.append(hit)
                else:
                    next(h for h in hits if h["id"] == hit["id"])["score"] += 0.1
        favour = {"project_discovery": "repository_summary", "repository": "repository_summary", "profile": "profile_readme"}.get(query_type)
        for hit in hits:
            if favour and hit["meta"].get("doc_type") in (favour, "profile_summary" if query_type == "profile" else favour):
                hit["score"] += 0.08
            if query_type == "career" and hit["meta"].get("source") == "linkedin":
                hit["score"] += 0.08
        hits.sort(key=lambda h: -h["score"])
        trace.search(search_text, hits)
        return Retrieved(query_type, facts, hits, max((h["score"] for h in hits), default=0.0), keyword)

    def select(self, retrieved: Retrieved) -> list[dict]:
        """The best chunks that fit the token budget, one per distinct text."""
        chosen, used = [], count_tokens(retrieved.facts)
        for hit in retrieved.hits:
            if hit["score"] < self.settings.similarity_cutoff and not retrieved.keyword_hits:
                continue
            cost = count_tokens(hit["text"])
            if used + cost > self.settings.context_tokens and chosen:
                break
            chosen.append(hit)
            used += cost
        return chosen
