"""Which technologies a document talks about, and how strongly.

  mentioned          the name appears (a credit, a roadmap item, an alternative)
  declared           listed as something the project requires or installs
  described_as_used  the text says the project is built with, uses or implements it

A README describes a project; it never proves hands-on skill or years of experience, and the assistant is told so."""

import re

from app.knowledge.markdown import Parsed
from app.knowledge.technologies import BY_NAME, find_technology, technologies_in

STACK_SECTION = re.compile(r"tech(nolog)|stack|built (with|using)|powered by", re.I)
USE_SECTION = re.compile(r"tech(nolog)|stack|built (with|using)|powered by|architecture|features?|overview|about|how it works|implementation|design|backend|frontend|tools|libraries|frameworks|highlights", re.I)
REQUIRE_SECTION = re.compile(r"prerequisite|requirement|install|getting started|set ?up|usage|running|quick ?start|dependenc|configuration|environment|deploy", re.I)
WEAK_SECTION = re.compile(r"licen[sc]e|contribut|acknowledg|credits?|thanks|related|alternatives?|roadmap|todo|inspir|references?|sponsors?|changelog|support|faq", re.I)
USE_SENTENCE = re.compile(r"\b(built (with|using|on)|made with|uses?|using|powered by|written in|developed (with|using|in)|implement(s|ed|ation)?|based on|backed by|runs? on|leverag\w+|integrat\w+|stack)\b", re.I)
REQUIRE_SENTENCE = re.compile(r"\b(requires?|required|prerequisites?|install(ed|ation)?|you(?:'ll| will)? need|make sure|must have|depends on|dependenc\w+)\b|\b(npm|yarn|pnpm|pip|pip3|poetry|composer|cargo|brew|apt(-get)?)\s+(install|add|i)\b", re.I)
SENTENCE = re.compile(r"(?<=[.!?])\s+")
RANK = {"mentioned": 1, "declared": 2, "described_as_used": 3}
CONFIDENCE = {"mentioned": 0.4, "declared": 0.7, "described_as_used": 0.9}


def _level(unit: str, section: str) -> str:
    if WEAK_SECTION.search(section):
        return "mentioned"
    if USE_SENTENCE.search(unit):
        return "described_as_used"
    if REQUIRE_SENTENCE.search(unit) or REQUIRE_SECTION.search(section):
        return "declared"
    if USE_SECTION.search(section) or section == "Overview":
        return "described_as_used"
    return "mentioned"


def _units(kind: str, text: str) -> list[str]:
    if kind in ("list", "code", "table"):
        return [line.strip(" -*+\t") for line in text.split("\n") if line.strip()]
    return [s for s in SENTENCE.split(" ".join(text.split())) if s]


def from_readme(parsed: Parsed) -> list[dict]:
    """Evidence items: {skill, category, type, level, text, section}. At most 3 per skill, the strongest first."""
    best: dict[tuple[str, str], dict] = {}
    for section in parsed.sections:
        for block in section.blocks:
            for unit in _units(block.kind, block.text):
                for name in technologies_in(unit):
                    level = _level(unit, section.label)
                    item = {"skill": name, "category": BY_NAME[name].category, "type": "readme", "level": level,
                            "text": unit[:240], "section": section.label}  # fmt: skip
                    key = (name, section.label)
                    if key not in best or RANK[level] > RANK[best[key]["level"]]:
                        best[key] = item
    grouped: dict[str, list[dict]] = {}
    for item in best.values():
        grouped.setdefault(item["skill"], []).append(item)
    out: list[dict] = []
    for items in grouped.values():
        items.sort(key=lambda i: -RANK[i["level"]])
        out.extend(items[:3])
    return out


def from_metadata(description: str | None, topics: list[str], languages: dict[str, float]) -> list[dict]:
    """GitHub's own labels: description, topics and language statistics."""
    out = []
    for name in technologies_in(description or ""):
        out.append({"skill": name, "category": BY_NAME[name].category, "type": "description", "level": "described_as_used", "text": (description or "")[:240], "section": "Description"})  # fmt: skip
    for topic in topics:
        found = find_technology(topic)
        if found:
            out.append({"skill": found.name, "category": found.category, "type": "topic", "level": "described_as_used", "text": f"GitHub topic '{topic}'", "section": "Topics"})  # fmt: skip
    for language, percent in languages.items():
        if percent >= 1.0:
            found = find_technology(language)
            out.append({"skill": found.name if found else language, "category": found.category if found else "language", "type": "language_stats", "level": "described_as_used", "text": f"{percent:.0f}% of this repository's code is {language} (GitHub language statistics)", "section": "Languages"})  # fmt: skip
    return out


def strongest_levels(evidence: list[dict]) -> dict[str, list[str]]:
    best: dict[str, str] = {}
    for item in evidence:
        if RANK[item["level"]] > RANK.get(best.get(item["skill"], ""), 0):
            best[item["skill"]] = item["level"]
    out: dict[str, list[str]] = {"described_as_used": [], "declared": [], "mentioned": []}
    for skill, level in best.items():
        out[level].append(skill)
    return {k: sorted(v) for k, v in out.items() if v}
