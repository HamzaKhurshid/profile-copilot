"""Heading-aware chunking (300-600 tokens), with a context header on every chunk.

Small neighbouring sections are merged. A section that is too big is split at block boundaries (paragraphs,
lists, code blocks), and only then is a short overlap repeated. A code block stays with its introduction.
Chunk ids are hashes of the document and the chunk text, so an edit re-embeds only the chunks that changed.
"""

import hashlib
import re
from dataclasses import dataclass

from app.knowledge.markdown import Block, Parsed, Section, count_tokens


@dataclass
class ChunkConfig:
    target: int = 500
    minimum: int = 300
    maximum: int = 800
    overlap: int = 40


@dataclass
class Chunk:
    text: str
    section: str
    tokens: int
    split: bool = False

    @property
    def hash(self) -> str:
        return hashlib.sha256(self.text.encode()).hexdigest()


def chunk_ids(document_key: str, chunks: list[Chunk]) -> list[str]:
    seen: dict[str, int] = {}
    ids = []
    for chunk in chunks:
        n = seen.get(chunk.hash, 0)
        seen[chunk.hash] = n + 1
        ids.append(hashlib.sha1(f"{document_key}:{chunk.hash}:{n}".encode()).hexdigest())
    return ids


def make_header(repository: str | None, description: str | None, document: str | None, section: str | None) -> str:
    lines = []
    if repository:
        lines.append(f"Repository: {repository}")
    description = " ".join((description or "").split())
    if description:
        lines.append(f"Repository Description: {description[:200]}")
    if document:
        lines.append(f"Document: {document}")
    if section:
        lines.append(f"Section: {section}")
    return "\n".join(lines)


def _tail(text: str, tokens: int) -> str:
    kept, total = [], 0
    for line in reversed(text.splitlines()):
        n = count_tokens(line)
        if kept and total + n > tokens:
            break
        if n > tokens and not kept:
            words = line.split()
            while words and count_tokens(" ".join(words)) > tokens:
                words.pop(0)
            return " ".join(words)
        kept.append(line)
        total += n
    return "\n".join(reversed(kept)).strip()


_SENTENCE = re.compile(r"(?<=[.!?])\s+")


def _split_text(text: str, limit: int) -> list[str]:
    if count_tokens(text) <= limit:
        return [text]
    units: list[str] = []
    for line in text.split("\n"):
        if count_tokens(line) <= limit:
            units.append(line)
            continue
        for sentence in _SENTENCE.split(line):
            if count_tokens(sentence) <= limit:
                units.append(sentence)
                continue
            current: list[str] = []
            for word in sentence.split(" "):
                if current and count_tokens(" ".join(current + [word])) > limit:
                    units.append(" ".join(current))
                    current = []
                current.append(word)
            if current:
                units.append(" ".join(current))
    parts, current, total = [], [], 0
    for unit in units:
        n = count_tokens(unit)
        if current and total + n > limit:
            parts.append("\n".join(current))
            current, total = [], 0
        current.append(unit)
        total += n
    return parts + ["\n".join(current)] if current else parts


def _split_code(block: str, limit: int) -> list[str]:
    lines = block.split("\n")
    if lines[0].lstrip().startswith(("```", "~~~")):
        fence = lines[0]
        closed = lines[-1].strip().startswith(("```", "~~~")) and len(lines) > 1
        body = lines[1:-1] if closed else lines[1:]
        return [f"{fence}\n{part}\n```" for part in _split_text("\n".join(body), max(limit - 6, 20))]
    return _split_text(block, limit)


def _glue(blocks: list[Block]) -> list[Block]:
    out: list[Block] = []
    for block in blocks:
        if block.kind == "code" and out and out[-1].kind in ("paragraph", "list") and out[-1].tokens + block.tokens < 450:
            out[-1] = Block(out[-1].kind, out[-1].text + "\n\n" + block.text)
        else:
            out.append(block)
    return out


def _pieces(blocks: list[Block], limit: int) -> list[str]:
    out: list[str] = []
    for block in blocks:
        if block.tokens <= limit:
            out.append(block.text)
        elif "```" in block.text or "~~~" in block.text:
            out.extend(_split_code(block.text, limit))
        else:
            out.extend(_split_text(block.text, limit))
    return out


def _heading(section: Section) -> str:
    return f"{'#' * max(2, min(section.level or 2, 6))} {section.path[-1]}" if section.path else ""


def chunk_markdown(parsed: Parsed, repository: str | None, description: str | None, document: str, cfg: ChunkConfig) -> list[Chunk]:
    longest = max((s.label for s in parsed.sections), key=len, default="Overview")
    cost = count_tokens(make_header(repository, description, document, longest)) + 2
    target = max(cfg.target - cost, 120)
    minimum = max(min(cfg.minimum - cost, target - 40), 60)
    maximum = max(cfg.maximum - cost, target + 40)
    out: list[Chunk] = []

    def emit(body: str, label: str, split: bool) -> None:
        header = make_header(repository, description, document, label)
        text = f"{header}\n\n{body.strip()}" if header else body.strip()
        out.append(Chunk(text, label, count_tokens(text), split))

    waiting: list[tuple[Section, str]] = []
    waiting_tokens = 0

    def flush() -> None:
        nonlocal waiting, waiting_tokens
        if waiting:
            body = "\n\n".join(t if i == 0 else f"{_heading(s)}\n{t}" for i, (s, t) in enumerate(waiting))
            emit(body, waiting[0][0].label, False)
        waiting, waiting_tokens = [], 0

    for section in parsed.sections:
        blocks = _glue(section.blocks)
        text = "\n\n".join(b.text for b in blocks)
        tokens = sum(b.tokens for b in blocks) + (count_tokens(_heading(section)) if waiting else 0)
        if tokens <= maximum:
            fits = waiting_tokens + tokens <= target or (waiting_tokens < minimum and waiting_tokens + tokens <= maximum)
            if waiting and not fits:
                flush()
            waiting.append((section, text))
            waiting_tokens += tokens
            continue
        flush()
        current, current_tokens = [], 0
        for piece in _pieces(blocks, target):
            n = count_tokens(piece)
            room = current_tokens + n <= target or (current_tokens < minimum and current_tokens + n <= maximum)
            if current and not room:
                body = "\n\n".join(current)
                emit(body, section.label, True)
                overlap = _tail(body, cfg.overlap)
                if overlap.count("```") % 2 or overlap.count("~~~") % 2:
                    overlap = ""  # never start a chunk inside a code fence
                current, current_tokens = ([overlap] if overlap else []), count_tokens(overlap)
            current.append(piece)
            current_tokens += n
        if current:
            emit("\n\n".join(current), section.label, True)
    flush()
    return out


def chunk_plain(text: str, repository: str | None, description: str | None, document: str, cfg: ChunkConfig) -> list[Chunk]:
    """Short generated documents (profile and repository summaries) normally stay as one chunk."""
    header = make_header(repository, description, document, None)
    parts = _split_text(text, max(cfg.maximum - count_tokens(header) - 4, 100))
    texts = [f"{header}\n\n{p}".strip() if header else p for p in parts]
    return [Chunk(t, document, count_tokens(t), len(parts) > 1) for t in texts]
