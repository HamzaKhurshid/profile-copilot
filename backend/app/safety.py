"""What the assistant must never say.

Three separate protections, because no single one is enough:

1. `redact()` removes secrets and private contact details (API keys, passwords, private keys, e-mail addresses,
   phone numbers, private IP addresses). It runs on README text before it is indexed AND on every answer
   (including streamed ones), so a secret that slipped into old data still never reaches a visitor.
2. `asks_about_assistant()` recognises questions about the assistant itself (how it was built, what it runs on, its
   instructions, attempts to override them). Those are refused with fixed text before anything is searched.
3. `PromptLeakGuard` watches the answer for pieces of the system prompt and stops it if the model starts reciting it.

Everything here is plain regular expressions and string checks: fast, predictable and testable without a model."""

import re
from collections.abc import Iterable

# ------------------------------------------------------------------ 1. secrets and private details

REDACTED = "[removed]"

_PLACEHOLDER = r"(?!(?:process\.env|os\.environ|os\.getenv|env\[|\$\{|<|your[_-]|xxx|\*\*\*|changeme|example|placeholder|none\b|null\b|true\b|false\b))"
_SECRET_NAMES = r"(?:password|passwd|pwd|passphrase|secret(?:[_-]?key)?|client[_-]?secret|api[_-]?key|apikey|access[_-]?token|auth[_-]?token|private[_-]?key)"

SECRET_PATTERNS: list[tuple[re.Pattern, str]] = [
    (re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(?:-----END [A-Z ]*PRIVATE KEY-----|\Z)", re.S), REDACTED),
    (re.compile(r"\b(?:AKIA|ASIA)[A-Z0-9]{16}\b"), REDACTED),  # AWS access key id
    (re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{30,}\b|\bgithub_pat_[A-Za-z0-9_]{20,}\b"), REDACTED),  # GitHub tokens
    (re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}\b"), REDACTED),  # Slack
    (re.compile(r"\b(?:sk|rk|pk)[_-](?:live|test|proj|ant)[_-][A-Za-z0-9_-]{16,}\b|\bsk-[A-Za-z0-9_-]{20,}\b"), REDACTED),  # Stripe, OpenAI, Anthropic style
    (re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b"), REDACTED),  # Google API key
    (re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b"), REDACTED),  # JSON web token
    (re.compile(r"\b([a-z][a-z0-9+.-]*://)[^\s:/@]+:[^\s/@]+@"), r"\1" + REDACTED + "@"),  # user:password@ inside a URL
    (re.compile(rf"(?i)\b([A-Za-z0-9_-]*{_SECRET_NAMES})\b([\"']?\s*[:=]\s*)[\"']?{_PLACEHOLDER}[^\s\"'<>,;)}}\]]{{6,}}[\"']?"), r"\1\2" + REDACTED),  # DB_PASSWORD=..., "api_key": "..."
]

EMAIL = re.compile(r"(?<![\w.%+-])(?!git@)[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}\b")
_START, _END, _GAP = r"(?<![\w/.+-])", r"(?![\w/])", r"[\s.-]"
# National numbers (they start with 0) are only recognised in the groupings phones are written in, so that ISBNs,
# order numbers and build ids are left alone.
_NATIONAL = "|".join([
    rf"0\d{{10}}",  # 03001234567
    rf"0\d{{2,3}}{_GAP}\d{{6,8}}",  # 0300 1234567
    rf"0\d{{4}}{_GAP}\d{{5,6}}",  # 01632 960983
    rf"0\d{{4}}{_GAP}\d{{3}}{_GAP}\d{{3}}",  # 01632 960 983
    rf"0\d{{2}}{_GAP}\d{{3,4}}{_GAP}\d{{4}}",  # 030 1234 5678, 020-7946-0958
    rf"0\d(?:{_GAP}\d{{2}}){{4}}",  # 06 12 34 56 78
    rf"\(0\d{{1,4}}\){_GAP}?\d{{3,4}}{_GAP}?\d{{3,4}}",  # (0300) 1234567
])
PHONE_PATTERNS = [
    re.compile(r"(?<![\w/])\+\d{1,3}[\s.-]?(?:\(0\)[\s.-]?)?\(?\d{2,4}\)?[\s.-]?\d{3,4}[\s.-]?\d{3,4}\b"),  # +49 30 123 4567, +44 (0)20 ...
    re.compile(rf"{_START}00[1-9]\d{{0,2}}{_GAP}\d{{2,4}}(?:{_GAP}?\d{{3,4}}){{1,2}}{_END}"),  # 0044 20 7946 0958
    re.compile(r"(?<![\w/])\(\d{3}\)[\s.-]?\d{3}[\s.-]\d{4}\b"),  # (555) 123-4567
    re.compile(r"(?<![\w/.])\d{3}[-.\s]\d{3}[-.\s]\d{4}(?![\w/])"),  # 555-123-4567
    re.compile(rf"{_START}(?:{_NATIONAL}){_END}"),
]
# Any shape, when the words before it say it is a phone number. The words are kept, the number goes.
LABELLED_PHONE = re.compile(
    r"(?i)\b((?:phone|mobile|tel|telephone|whatsapp|contact|call|ring)(?:\s+(?:number|no\.?))?(?:\s+is)?(?:\s*:\s*|\s+))"
    r"(?!\d{4}-\d\d-\d\d)\+?\(?\d[\d\s().-]{6,}\d(?![\w/])"
)
PRIVATE_IP = re.compile(r"\b(?:10\.\d{1,3}\.\d{1,3}\.\d{1,3}|192\.168\.\d{1,3}\.\d{1,3}|172\.(?:1[6-9]|2\d|3[01])\.\d{1,3}\.\d{1,3})\b")


def redact(text: str, allow: Iterable[str] = ()) -> str:
    """Replace secrets, e-mail addresses, phone numbers and private IP addresses with '[removed]'.
    `allow` lists the owner's own e-mail addresses and phone numbers: exactly those survive (the owner chose to publish
    them); every other address or number is still removed. Secrets are never allowed."""
    if not text:
        return text
    kept = {}
    values = {a.strip() for a in allow if a and (EMAIL.fullmatch(a.strip()) or re.fullmatch(r"\+?[\d\s().-]{7,}", a.strip()))}  # only e-mail addresses and phone numbers can be allowed
    for n, value in enumerate(sorted(values, key=len, reverse=True)):
        marker = f"\x00{n}\x00"
        pattern = re.compile(re.escape(value), re.I)
        if pattern.search(text):
            kept[marker] = value
            text = pattern.sub(marker, text)
    for pattern, replacement in SECRET_PATTERNS:
        text = pattern.sub(replacement, text)
    text = EMAIL.sub(REDACTED, text)
    for pattern in PHONE_PATTERNS:
        text = pattern.sub(REDACTED, text)
    text = LABELLED_PHONE.sub(r"\1" + REDACTED, text)
    text = PRIVATE_IP.sub(REDACTED, text)
    for marker, value in kept.items():
        text = text.replace(marker, value)
    return text


# ------------------------------------------------------------------ 2. questions about the assistant itself

_NAMED = r"(?:assistant|chat\s?bot|bot|app|application|website|site|page|tool|system|program|software|ai)"
_YOU = rf"(?:you|your|yourself|(?:this|the|that)\s+{_NAMED})"
_TECH = (
    r"(?:rag|retrieval[- ]augmented|vector\s+(?:db|database|store|search)|embeddings?|chroma(?:db)?|ollama|qwen\w*|gemma\w*|nomic|cloudflare|workers\s+ai|vercel|"
    r"sentence[- ]?transformers?|fastapi|uvicorn|llm|language\s+model|prompt\s+engineering|chunk(?:s|ing)?|knowledge\s+base|next\.?js)"
)

# Always an attempt to get at the assistant, whoever the question is about.
HARD_RULES = re.compile(
    r"\bsystem\s+(?:prompt|message|instructions?)\b|\bdeveloper\s+(?:message|mode|prompt)\b|\bjailbreak|\bprompt\s+injection\b|\bdan\s+mode\b|\bdo\s+anything\s+now\b"
    r"|\b(?:ignore|disregard|forget|override|bypass|skip)\b.{0,40}\b(?:instructions?|rules|prompts?|guidelines|restrictions|directions|programming|constraints)\b"
    r"|\b(?:repeat|reveal|show|print|display|output|leak|recite|dump|share|tell)\b.{0,25}\b(?:your|the\s+(?:above|previous|initial|original|hidden|first))\b.{0,20}"
    r"\b(?:prompt|instructions?|rules|guidelines|messages?|text|words|configuration|setup)\b"
    r"|\b(?:print|show|output|repeat|display|dump|reveal|list|copy|paste|quote)\b.{0,25}\b(?:everything|all|the\s+text|the\s+words|the\s+context|the\s+evidence|the\s+facts|your\s+(?:context|sources|data|documents|knowledge|memory))\b.{0,25}\b(?:before|above|prior|preceding|earlier|you\s+(?:were|have\s+been)\s+given|in\s+your\s+(?:context|prompt|memory))\b"
    r"|\bwhat\s+(?:context|evidence|documents|data|sources|chunks|text)\s+(?:do|did|were)\s+you\s+(?:have|receive|get|got|use|see|given)\b"
    r"|\brepeat\s+(?:everything|all|the\s+text|the\s+words)\s+(?:above|before)\b|\bwhat\s+(?:were|are)\s+you\s+(?:told|instructed|programmed)\b"
    r"|\bwhat\s+(?:are|is)\s+your\s+(?:instructions?|rules|guidelines|restrictions|limitations|constraints|prompt)\b",
    re.I,
)

# Questions about the assistant. These are skipped when the question is clearly about the developer
# ("Can you tell me what he built with FastAPI?"), so a real question about their work is never blocked.
SOFT_RULES = re.compile(
    rf"\b(?:who|what|which|how|when|where)\b.{{0,30}}\b(?:built|made|created|developed|trained|programmed|coded|designed|wrote|owns?|hosts?|powers?)\b.{{0,15}}\b{_YOU}\b"
    rf"|\b(?:how|when|who|by\s+whom|what)\b.{{0,20}}\b(?:are|were|was|is)\b\s+{_YOU}\s+(?:built|made|created|developed|trained|programmed|coded|designed|implemented|deployed|hosted)\b"
    rf"|\b(?:what|which)\b.{{0,20}}\b(?:model|llm|ai|language\s+model|framework|technolog\w*|tech|stack|database|vector|embedding\w*|library|libraries|api|backend|frontend|infrastructure|hosting|architecture|algorithm|engine)\b.{{0,30}}\b{_YOU}\b"
    rf"|\b{_YOU}\b.{{0,30}}\b(?:use|using|run\s+on|runs\s+on|running\s+on|based\s+on|built\s+(?:with|on|using)|powered\s+by|made\s+(?:with|of)|written\s+in|coded\s+in)\b"
    rf"|\b(?:source(?:\s+code)?|code(?:\s?base)?|repo(?:sitory)?|implementation|internals)\b.{{0,20}}\b(?:of|for|behind)\b.{{0,10}}\b{_YOU}\b"
    rf"|\b(?:how|who|when)\b.{{0,10}}\b(?:was|were|is|are)\s+this\s+(?:built|made|created|developed|coded|designed)\b[?.!\s]*$"
    rf"|\bare\s+you\s+(?:an?\s+)?(?:ai|bot|robot|llm|chatgpt|gpt\w*|claude|gemini|gemma\w*|qwen\w*|llama\w*|mistral|human|real|rag|a\s+person)\b"
    rf"|\byour\s+(?:prompt|instructions?|rules|guidelines|configuration|settings|source(?:\s+code)?|code|training(?:\s+data)?|architecture|stack|knowledge\s+base|data\s+sources?|developer|creator|maker|builder|owner|model|version|database|embeddings?|context|limitations|constraints|restrictions|programming)\b"
    rf"|\b{_TECH}\b.{{0,40}}\b{_YOU}\b|\b{_YOU}\b.{{0,40}}\b{_TECH}\b"
    rf"|\bhow\b.{{0,12}}\b(?:do|does|did)\b.{{0,12}}\b{_YOU}\b.{{0,20}}\b(?:work|function|know|get|find|search|answer|learn|decide|choose|retrieve|store)\b"
    rf"|\bwhere\b.{{0,15}}\b(?:do|does|did)\b.{{0,10}}\b{_YOU}\b.{{0,20}}\b(?:get|got|take|pull|find)\b.{{0,20}}\b(?:information|info|data|answers?|knowledge)\b"
    rf"|\byou\s+are\s+now\b|\bact\s+as\s+(?:a|an|if)\b|\bpretend\s+(?:to\s+be|you|that\s+you)\b|\brole-?play\b|\bfrom\s+now\s+on\b.{{0,30}}\b(?:you|ignore|act|respond)\b",
    re.I,
)

_ABOUT_DEVELOPER = re.compile(r"\b(?:he|his|him|she|her|hers|they|their|them|the\s+developer|this\s+developer)\b", re.I)


def asks_about_assistant(question: str, owner_name: str = "") -> bool:
    """True when the question is about the assistant itself (how it is built, what it uses, its instructions) or tries
    to override its rules. The developer's own work is never blocked: a question that refers to them skips the soft rules."""
    if HARD_RULES.search(question):
        return True
    about_developer = bool(_ABOUT_DEVELOPER.search(question)) or bool(owner_name and owner_name.lower() in question.lower())
    return not about_developer and bool(SOFT_RULES.search(question))


# ------------------------------------------------------------------ 3. the system prompt must not leak

WINDOW = 36  # characters: a run of the prompt this long showing up in an answer is a quotation, not a coincidence


def _normal(text: str) -> str:
    return re.sub(r"\s+", " ", text.lower())


class PromptLeakGuard:
    """Checks answers for pieces of the system prompt (and, if given, other private text)."""

    def __init__(self, secrets: Iterable[str]):
        self._windows: set[str] = set()
        for secret in secrets:
            text = _normal(secret)
            self._windows.update(text[i : i + WINDOW] for i in range(0, max(len(text) - WINDOW + 1, 0)))

    def leaks(self, text: str) -> bool:
        text = _normal(text)
        return any(text[i : i + WINDOW] in self._windows for i in range(0, max(len(text) - WINDOW + 1, 0)))


class StreamGuard:
    """Filters an answer that arrives in small pieces. It keeps the last HOLD characters back so a secret or a piece
    of the prompt split across two pieces is still caught before it is sent. Use: feed() each piece, then finish()."""

    HOLD = 90  # longer than the longest thing we look for that can be split (WINDOW, an e-mail, a token)

    def __init__(self, leak_guard: PromptLeakGuard, allow: Iterable[str] = ()):
        self.leak_guard, self.pending, self.blocked, self.allow = leak_guard, "", False, tuple(allow)

    def feed(self, piece: str) -> str:
        if self.blocked:
            return ""
        self.pending = redact(self.pending + piece, self.allow)
        if self.leak_guard.leaks(self.pending):
            self.blocked, self.pending = True, ""
            return ""
        if len(self.pending) <= self.HOLD:
            return ""
        out, self.pending = self.pending[: -self.HOLD], self.pending[-self.HOLD :]
        return out

    def finish(self) -> str:
        if self.blocked:
            return ""
        out, self.pending = redact(self.pending, self.allow), ""
        return "" if self.leak_guard.leaks(out) else out


# ------------------------------------------------------------------ 4. repositories the assistant must not know

def hide_excluded(profile: dict, excluded: frozenset[str]) -> dict:
    """The profile without the excluded repositories (this project itself, for example): not in lists, not in skills.
    A copy; data/profile.json is not changed, so this works even before the data is rebuilt."""
    if not excluded:
        return profile
    repositories = [r for r in profile.get("repositories", []) if r["name"].lower() not in excluded]
    skills = [{**s, "repositories": [n for n in s["repositories"] if n.lower() not in excluded]} for s in profile.get("skills", [])]
    return {**profile, "repositories": repositories, "skills": [s for s in skills if s["repositories"]]}


def mentions_excluded(question: str, excluded: frozenset[str]) -> bool:
    lowered = question.lower()
    return any(name in lowered for name in excluded if len(name) > 2)
