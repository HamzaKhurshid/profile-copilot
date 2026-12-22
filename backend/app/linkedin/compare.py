"""Where GitHub and LinkedIn disagree. Only fields that exist on both sides in structured form are compared:
name, headline against bio, current employer against GitHub company, and location. Plain code; a partial match
is not a difference."""

import re
import unicodedata

_SUFFIXES = {"inc", "llc", "ltd", "limited", "pvt", "private", "corp", "corporation", "co", "company", "gmbh", "plc", "the", "and"}
_FILLER = {"and", "the", "at", "of", "for", "with", "in", "a", "an", "to", "on"}


def _tokens(text: str, drop: set[str] = frozenset()) -> set[str]:
    plain = "".join(c for c in unicodedata.normalize("NFKD", text or "") if not unicodedata.combining(c))  # José is Jose
    return {t for t in re.findall(r"[a-z0-9]+", plain.lower()) if t not in drop and len(t) > 1}


def _same_name(a: str, b: str) -> bool:
    ta, tb = _tokens(a), _tokens(b)
    return not ta or not tb or ta <= tb or tb <= ta or len(ta & tb) >= 2


def _same_headline(headline: str, bio: str) -> bool:
    ta, tb = _tokens(headline, _FILLER), _tokens(bio, _FILLER)
    return not ta or not tb or len(ta & tb) >= 2 or ta <= tb or tb <= ta


def _same_company(a: str, b: str) -> bool:
    ta, tb = _tokens(a.lstrip("@"), _SUFFIXES), _tokens(b.lstrip("@"), _SUFFIXES)
    return not ta or not tb or bool(ta & tb)


def _same_place(a: str, b: str) -> bool:
    ta, tb = _tokens(a), _tokens(b)
    return not ta or not tb or bool(ta & tb)


def current_employer(linkedin: dict) -> str:
    for job in linkedin.get("experience", []):
        if job.get("current") and job.get("company"):
            return job["company"]
    return ""


def differences(profile: dict) -> list[dict]:
    """[{field, linkedin, github}] for each field whose two values do not match. Empty when LinkedIn is not imported."""
    ln = profile.get("linkedin")
    if not ln:
        return []
    gh, owner = profile.get("github") or {}, profile.get("owner") or {}
    found = []
    checks = [
        ("name", ln.get("name", ""), gh.get("name") or owner.get("name") or "", _same_name),
        ("headline", ln.get("headline", ""), gh.get("bio") or "", _same_headline),
        ("employer", current_employer(ln), gh.get("company") or "", _same_company),
        ("location", ln.get("location", ""), gh.get("location") or "", _same_place),
    ]
    for field, on_linkedin, on_github, same in checks:
        if on_linkedin and on_github and not same(on_linkedin, on_github):
            found.append({"field": field, "linkedin": on_linkedin, "github": on_github})
    return found


LABELS = {"name": "name", "headline": "headline", "employer": "current employer", "location": "location"}


def sentence(difference: dict, contact_hint: str = "") -> str:
    label = LABELS[difference["field"]]
    return (f"On LinkedIn the {label} is \"{difference['linkedin']}\"; on GitHub it is \"{difference['github']}\". "
            f"One of them may not have been updated recently, so it is worth asking directly to clarify{contact_hint}.")  # fmt: skip
