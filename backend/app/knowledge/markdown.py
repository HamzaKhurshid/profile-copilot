"""Clean a README and cut it into sections made of blocks. markdown-it-py finds the real structure."""

import html
import re
from dataclasses import dataclass, field

from markdown_it import MarkdownIt

_TOKEN = re.compile(r"\w+|[^\w\s]")


def count_tokens(text: str) -> int:
    """Approximate token count: words and punctuation marks."""
    return len(_TOKEN.findall(text))


PARSER = MarkdownIt("commonmark").enable("table")
FENCE = re.compile(r"^([ \t]*(```|~~~).*?^[ \t]*\2[ \t]*$)", re.MULTILINE | re.DOTALL)
COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)
MEDIA = re.compile(r"<(svg|video|audio|iframe|script|style)\b.*?</\1\s*>", re.IGNORECASE | re.DOTALL)
HTML_IMG = re.compile(r"<img\b(?:[^>\"']|\"[^\"]*\"|'[^']*')*>", re.IGNORECASE)
LINKED_IMAGE = re.compile(r"\[\s*!\[([^\]]*)\]\(([^)]*)\)\s*\]\([^)]*\)")
IMAGE = re.compile(r"!\[([^\]]*)\]\(([^)]*)\)")
HTML_TAG = re.compile(r"</?[A-Za-z][A-Za-z0-9\-]*\b[^>]*>")
LINK = re.compile(r"\[([^\]]+)\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
TOC_LINE = re.compile(r"^\s*(?:[-*+]|\d+\.)\s*\[[^\]]+\]\(#[^)]*\)\s*$")
BADGE = re.compile(r"shields\.io|badge|travis-ci|codecov", re.IGNORECASE)


def _clean_text(text: str) -> str:
    text = MEDIA.sub("", COMMENT.sub("", text))

    def image(match):
        alt, url = match.group(1).strip(), match.group(2)
        if BADGE.search(url) or len(alt) < 8 or alt.lower().startswith(("badge", "build", "license")):
            return ""
        return f"(image: {alt})"

    text = IMAGE.sub(image, LINKED_IMAGE.sub(image, text))
    text = HTML_TAG.sub("", HTML_IMG.sub("", text))
    text = "\n".join(line for line in text.split("\n") if not TOC_LINE.match(line))
    text = re.sub(r"\*\*(.+?)\*\*", r"\1", text)
    text = LINK.sub(lambda m: m.group(1) if m.group(2).startswith("#") or m.group(1) == m.group(2) else f"{m.group(1)} ({m.group(2)})", text)
    text = re.sub(r"\[\s*\]\([^)]*\)", "", text)
    return html.unescape(text)


def clean_markdown(text: str) -> str:
    """Remove badges, HTML, hidden comments and tables of contents. Code blocks are kept exactly as written."""
    text = text.replace("\r\n", "\n").replace("\r", "\n").lstrip("﻿")
    parts = FENCE.split(text)
    cleaned = "".join(p if i % 3 == 1 else "" if i % 3 == 2 else _clean_text(p) for i, p in enumerate(parts))
    return re.sub(r"\n{3,}", "\n\n", cleaned).strip()


@dataclass
class Block:
    kind: str  # paragraph | list | code | table | quote
    text: str

    @property
    def tokens(self) -> int:
        return count_tokens(self.text)


@dataclass
class Section:
    path: list[str]
    level: int = 0
    blocks: list[Block] = field(default_factory=list)

    @property
    def label(self) -> str:
        return " > ".join(self.path) if self.path else "Overview"


@dataclass
class Parsed:
    title: str | None
    sections: list[Section]


KINDS = {
    "paragraph_open": "paragraph", "bullet_list_open": "list", "ordered_list_open": "list",
    "fence": "code", "code_block": "code", "table_open": "table", "blockquote_open": "quote",
}  # fmt: skip


def parse_markdown(text: str) -> Parsed:
    text = clean_markdown(text)
    lines = text.split("\n")
    tokens = PARSER.parse(text)
    h1s = sum(1 for t in tokens if t.type == "heading_open" and t.tag == "h1" and t.level == 0)
    title, stack, sections = None, [], [Section([])]
    for i, token in enumerate(tokens):
        if token.level != 0 or token.map is None:
            continue
        if token.type == "heading_open":
            level, name = int(token.tag[1]), re.sub(r"[*_`]+", "", tokens[i + 1].content).strip()
            if not name:
                continue
            if level == 1 and h1s == 1:
                title, stack = name, []  # the lone H1 is the document title, not part of the section path
            else:
                while stack and stack[-1][0] >= level:
                    stack.pop()
                stack.append((level, name))
            path = [n for _, n in stack]
            if path != sections[-1].path:
                sections.append(Section(path, level))
        elif token.type in KINDS:
            body = "\n".join(lines[token.map[0] : token.map[1]]).rstrip()
            if body.strip():
                sections[-1].blocks.append(Block(KINDS[token.type], body))
    return Parsed(title, [s for s in sections if s.blocks])


def lead_paragraph(parsed: Parsed, max_tokens: int = 90) -> str:
    """The first real prose paragraph: what the project says it is."""
    for section in parsed.sections:
        for block in section.blocks:
            if block.kind != "paragraph" or block.tokens < 12:
                continue
            words = " ".join(block.text.split()).split(" ")
            kept = words[:]
            while count_tokens(" ".join(kept)) > max_tokens and len(kept) > 8:
                kept.pop()
            out = " ".join(kept)
            return out if len(kept) == len(words) else out.rstrip(",;:") + "..."
    return ""
