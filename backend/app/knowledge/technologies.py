"""The technology registry. To support another technology, add one `tech(...)` line.

`aliases` match in any capitalisation. `exact` aliases must be written exactly like that, which keeps ordinary
words ("react to", "go to") from being read as technologies."""

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Technology:
    name: str
    category: str
    aliases: tuple[str, ...] = ()
    exact: tuple[str, ...] = ()


REGISTRY: list[Technology] = []


def tech(name, category, aliases=(), exact=()):
    REGISTRY.append(Technology(name, category, tuple(aliases), tuple(exact)))


tech("JavaScript", "language", ["javascript"])
tech("TypeScript", "language", ["typescript"])
tech("Python", "language", ["python"])
tech("Java", "language", ["java"])
tech("PHP", "language", ["php"])
tech("Go", "language", ["golang"])
tech("Rust", "language", [], ["Rust"])
tech("C#", "language", [], ["C#"])
tech("Kotlin", "language", ["kotlin"])
tech("Swift", "language", ["swiftui"])
tech("React", "frontend", ["react.js", "reactjs"], ["React"])
tech("Next.js", "frontend", ["next.js", "nextjs"])
tech("Vue", "frontend", ["vue.js", "vuejs"], ["Vue"])
tech("Angular", "frontend", ["angularjs"], ["Angular"])
tech("Svelte", "frontend", ["svelte", "sveltekit"])
tech("Tailwind CSS", "frontend", ["tailwind css", "tailwindcss", "tailwind"])
tech("React Native", "frontend", ["react native"])
tech("Flutter", "frontend", ["flutter"])
tech("Node.js", "backend", ["node.js", "nodejs"], ["Node"])
tech("Express", "backend", ["express.js", "expressjs"], ["Express"])
tech("NestJS", "backend", ["nestjs", "nest.js"])
tech("FastAPI", "backend", ["fastapi"])
tech("Django", "backend", ["django"])
tech("Flask", "backend", [], ["Flask"])
tech("Laravel", "backend", ["laravel"])
tech("Spring Boot", "backend", ["spring boot", "springboot"])
tech("GraphQL", "backend", ["graphql"])
tech("PostgreSQL", "database", ["postgresql", "postgres"])
tech("MySQL", "database", ["mysql", "mariadb"])
tech("MongoDB", "database", ["mongodb", "mongoose"])
tech("Redis", "database", ["redis"])
tech("SQLite", "database", ["sqlite", "sqlite3"])
tech("Elasticsearch", "database", ["elasticsearch"])
tech("Supabase", "database", ["supabase"])
tech("Prisma", "database", [], ["Prisma"])
tech("ChromaDB", "database", ["chromadb"])
tech("OpenAI", "ai", ["openai", "chatgpt"])
tech("LangChain", "ai", ["langchain"])
tech("LangGraph", "ai", ["langgraph"])
tech("Hugging Face", "ai", ["hugging face", "huggingface"])
tech("PyTorch", "ai", ["pytorch"])
tech("TensorFlow", "ai", ["tensorflow"])
tech("Ollama", "ai", ["ollama"])
tech("RAG", "ai", ["retrieval-augmented generation", "retrieval augmented generation"], ["RAG"])
tech("AWS", "infrastructure", ["amazon web services"], ["AWS"])
tech("Azure", "infrastructure", [], ["Azure"])
tech("GCP", "infrastructure", ["google cloud"], ["GCP"])
tech("Docker", "infrastructure", ["docker"])
tech("Kubernetes", "infrastructure", ["kubernetes", "k8s"])
tech("Firebase", "infrastructure", ["firebase"])
tech("Vercel", "infrastructure", [], ["Vercel"])
tech("Terraform", "infrastructure", ["terraform"])
tech("GitHub Actions", "infrastructure", ["github actions"])
tech("JWT", "integration", ["jwt", "json web token"])
tech("OAuth", "integration", ["oauth", "oauth2"])
tech("Stripe", "integration", ["stripe"])
tech("PayPal", "integration", ["paypal"])
tech("Razorpay", "integration", ["razorpay"])
tech("WebSockets", "integration", ["websocket", "websockets", "socket.io"])

BY_NAME = {t.name: t for t in REGISTRY}
# spellings people type in questions
QUERY_ALIASES = {
    "nest": "NestJS", "node": "Node.js", "next": "Next.js", "postgres": "PostgreSQL", "pg": "PostgreSQL", "mongo": "MongoDB",
    "js": "JavaScript", "ts": "TypeScript", "k8s": "Kubernetes", "gpt": "OpenAI", "hf": "Hugging Face", "tailwind": "Tailwind CSS",
    "spring": "Spring Boot", "react": "React", "vue": "Vue", "angular": "Angular", "express": "Express", "aws": "AWS",
    "python": "Python", "java": "Java", "rust": "Rust", "golang": "Go", "chroma": "ChromaDB",
}  # fmt: skip


def key_of(text: str) -> str:
    return "".join(ch for ch in text.lower() if ch.isalnum() or ch in "+#")


_BY_KEY: dict[str, Technology] = {key_of(t.name): t for t in REGISTRY}
for _t in REGISTRY:
    for _a in (*_t.aliases, *_t.exact):
        _BY_KEY.setdefault(key_of(_a), _t)
for _a, _n in QUERY_ALIASES.items():
    _BY_KEY.setdefault(key_of(_a), BY_NAME[_n])


def find_technology(text: str) -> Technology | None:
    return _BY_KEY.get(key_of(text))


def _compile(t: Technology) -> re.Pattern | None:
    parts = [rf"(?i:{re.escape(a)})" for a in sorted(t.aliases, key=len, reverse=True)]
    parts += [re.escape(a) for a in sorted(t.exact, key=len, reverse=True)]
    parts.append(rf"(?i:{re.escape(t.name)})") if t.name.lower() == t.name.lower() and len(t.name) > 3 else None
    return re.compile(rf"(?<![\w.\-/@])(?:{'|'.join(parts)})(?![\w\-]|\.\w)") if parts else None


PATTERNS = {t.name: _compile(t) for t in REGISTRY}


def technologies_in(text: str) -> list[str]:
    return [name for name, pattern in PATTERNS.items() if pattern and pattern.search(text)]


def technologies_in_question(question: str) -> list[str]:
    """Technologies named in a question, including casual spellings ('nest', 'postgres')."""
    found = technologies_in(question)
    for word in re.findall(r"[A-Za-z0-9.+#]+", question):
        tech_ = _BY_KEY.get(key_of(word))
        if tech_ and tech_.name not in found and key_of(word) in {key_of(a) for a in QUERY_ALIASES}:
            found.append(tech_.name)
    return found
