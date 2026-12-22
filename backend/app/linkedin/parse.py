"""Read a LinkedIn "Save to PDF" profile into structured data. Plain code, no model: nothing can be invented.

LinkedIn's PDF has fixed English section headings (Contact, Top Skills, Languages, Certifications, Summary,
Experience, Education, ...). The text is split by those headings. A section that does not parse into entries is
kept as plain text, never dropped. The import report (see pipeline) shows the owner what was read so a layout
change is noticed, not silently wrong."""

import re
from pathlib import Path

from app.knowledge.technologies import find_technology, technologies_in

HEADINGS = {
    "contact": "contact", "top skills": "top_skills", "skills": "top_skills", "languages": "languages",
    "certifications": "certifications", "honors-awards": "honors", "honors & awards": "honors", "honors and awards": "honors",
    "publications": "publications", "patents": "patents", "courses": "courses", "summary": "summary", "about": "summary",
    "experience": "experience", "education": "education", "projects": "projects", "volunteer experience": "volunteer",
    "recommendations": "recommendations", "interests": "interests",
}
MAIN_STARTS = ("summary", "experience", "education")  # where the main column begins

PAGE_FOOTER = re.compile(r"^(page\s+\d+\s+of\s+\d+|\d+\s*/\s*\d+)$", re.I)
MONTH = r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)"
DATE_RANGE = re.compile(rf"^(?P<start>(?:{MONTH}\s+)?\d{{4}})\s*[-–]\s*(?P<end>(?:{MONTH}\s+)?\d{{4}}|Present)(?:\s*\((?P<duration>[^)]*)\))?$", re.I)
DURATION_ONLY = re.compile(r"^\d+\s+(?:years?|yrs?|months?|mos?)(?:\s+\d+\s+(?:months?|mos?))?$", re.I)
PAREN_YEARS = re.compile(rf"\((?:{MONTH}\s+)?\d{{4}}\s*[-–]\s*(?:{MONTH}\s+)?(?:\d{{4}}|Present)\)", re.I)
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")
PHONE = re.compile(r"\+?\d[\d\s().-]{6,}\d")
LOCATION_LIKE = re.compile(r"^[^\d@:/]{2,60}$")


class LinkedInError(Exception):
    """The PDF could not be read as a LinkedIn profile. The message is meant for the person running the app."""


def read_pdf_text(path: str | Path) -> str:
    from pypdf import PdfReader
    from pypdf.errors import PyPdfError

    try:
        reader = PdfReader(str(path))
        pages = [page.extract_text() or "" for page in reader.pages]
    except (OSError, PyPdfError, ValueError) as error:
        raise LinkedInError(f"Could not open {path} as a PDF ({error}).") from error
    text = "\n".join(pages)
    if len(text.strip()) < 40:
        raise LinkedInError("The PDF has no readable text (it may be a scanned image). Save your profile again with LinkedIn's \"Save to PDF\".")
    return text


def _lines(text: str) -> list[str]:
    out = []
    for raw in text.replace("\r", "\n").split("\n"):
        line = re.sub(r"\s+", " ", raw).strip()
        if line and not PAGE_FOOTER.match(line):
            out.append(line)
    return out


def split_sections(lines: list[str]) -> dict[str, list[str]]:
    sections: dict[str, list[str]] = {"_start": []}
    current = "_start"
    for line in lines:
        key = HEADINGS.get(line.lower().rstrip(":"))
        if key and line.lower().rstrip(":") in HEADINGS and len(line) < 30:
            current = key
            sections.setdefault(current, [])
            continue
        sections[current].append(line)
    return sections


def _tokens(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", text.lower())


def _looks_like_location(line: str) -> bool:
    return bool(LOCATION_LIKE.match(line)) and ("," in line or line.lower().endswith(("area", "region", "metropolitan area")))


def _find_identity(sections: dict[str, list[str]], owner_name: str) -> dict:
    """Name, headline and location sit at the top of the main column, which in the extracted text can land at the
    end of a sidebar section. Found by the owner's name; failing that, by the lines just before the main sections."""
    wanted = _tokens(owner_name)
    for key, lines in sections.items():
        for i, line in enumerate(lines):
            tokens = _tokens(line)
            if wanted and tokens and (tokens == wanted or (len(tokens) >= 2 and tokens[0] == wanted[0] and tokens[-1] == wanted[-1])):
                return _identity_at(sections, key, i)
    for key, lines in sections.items():
        if key in ("_start", "top_skills", "languages", "certifications", "honors", "contact") and len(lines) >= 3 and any(m in sections for m in MAIN_STARTS):
            for i in range(len(lines) - 1, 1, -1):
                if _looks_like_location(lines[i]):
                    return _identity_at(sections, key, max(i - 2, 0))
    return {"name": "", "headline": "", "location": ""}


def _identity_at(sections: dict[str, list[str]], key: str, i: int) -> dict:
    lines = sections[key]
    window = lines[i + 1 : i + 5]
    k = next((n for n, line in enumerate(window) if _looks_like_location(line)), None)
    if k is None:
        headline, location, used = " ".join(window[:1]), "", 1 + min(1, len(window))
    else:
        headline, location, used = " ".join(window[:k]), window[k], k + 2
    sections[key] = lines[:i] + lines[i + used :]
    return {"name": lines[i], "headline": headline, "location": location}


def _parse_contact(lines: list[str]) -> dict:
    joined: list[str] = []
    for line in lines:  # "(LinkedIn)" or "(Portfolio)" on a line of its own belongs to the address above it
        if re.fullmatch(r"\([A-Za-z ]+\)", line) and joined:
            joined[-1] += " " + line
        else:
            joined.append(line)
    emails = sorted({m.group(0) for line in joined for m in EMAIL.finditer(line)})
    phones = []
    for line in joined:
        if EMAIL.search(line) or "www." in line or "http" in line:
            continue
        for m in PHONE.finditer(line):
            digits = re.sub(r"\D", "", m.group(0))
            if 8 <= len(digits) <= 15:
                phones.append(m.group(0).strip())
    links = []
    for line in joined:
        if EMAIL.search(line):
            continue
        if re.search(r"(www\.|https?://|\.com|\.io|\.dev|\.net|\.org)", line):
            label = re.search(r"\(([^)]+)\)\s*$", line)
            url = re.sub(r"\s*\([^)]+\)\s*$", "", line).strip()
            links.append({"url": url if url.startswith("http") else "https://" + url, "label": label.group(1) if label else ""})
    return {"emails": emails, "phones": list(dict.fromkeys(phones)), "links": links}


def _entries_by_date(lines: list[str], with_company: bool) -> list[dict]:
    """Experience and project entries. A date range line anchors each entry; the line above it is the title and, for
    jobs, the one above that is the company (or the company is carried over from the previous role)."""
    dates = [i for i, line in enumerate(lines) if DATE_RANGE.match(line)]
    if not dates:
        return []
    starts: list[dict] = []
    previous_company = ""
    group = False
    for n, d in enumerate(dates):
        title = lines[d - 1] if d >= 1 else ""
        title_idx, company, company_idx = d - 1, "", d - 1
        if with_company:
            above = lines[d - 2] if d >= 2 else ""
            floor = dates[n - 1] + 1 if n else 0
            if d - 2 >= floor and DURATION_ONLY.match(above) and d - 3 >= floor:
                company, company_idx, group = lines[d - 3], d - 3, True  # first role of a company with several roles
            elif d - 2 >= floor and group and (len(above) > 50 or above.endswith((".", ",", ";", ":"))):
                company, company_idx = previous_company, d - 1  # a further role at the same company
            elif d - 2 >= floor:
                company, company_idx, group = above, d - 2, False
            else:
                company, company_idx = previous_company, d - 1
            previous_company = company
        starts.append({"title": title, "company": company, "title_idx": title_idx, "company_idx": company_idx, "date_idx": d})
    entries = []
    for n, s in enumerate(starts):
        end = starts[n + 1]["company_idx"] if n + 1 < len(starts) else len(lines)
        body = lines[s["date_idx"] + 1 : end]
        match = DATE_RANGE.match(lines[s["date_idx"]])
        location = ""
        if body and len(body[0]) <= 60 and not body[0].endswith((".", ",", ";", ":")) and ("," in body[0] or len(body[0].split()) <= 4):
            location, body = body[0], body[1:]
        entries.append({
            "title": s["title"], "company": s["company"], "start": match.group("start"), "end": match.group("end"),
            "current": match.group("end").lower() == "present", "duration": match.group("duration") or "",
            "location": location, "description": " ".join(body).strip(),
        })
    return entries


def _parse_education(lines: list[str]) -> list[dict]:
    entries, buffer = [], []
    for line in lines:
        buffer.append(line)
        if PAREN_YEARS.search(line):
            entries.append({"school": buffer[0], "detail": " ".join(buffer[1:])})
            buffer = []
    if buffer:
        entries.append({"school": buffer[0], "detail": " ".join(buffer[1:])})
    return entries


def _canonical(name: str) -> str:
    tech = find_technology(name)
    return tech.name if tech else name


def parse_profile(text: str, owner_name: str = "") -> dict:
    """Structured LinkedIn data from the PDF's text. Contact details are included here (the owner's own); the caller
    decides where they may be shown."""
    lines = _lines(text)
    sections = split_sections(lines)
    if not any(k in sections for k in ("experience", "education", "summary", "top_skills")):
        raise LinkedInError("This does not look like a LinkedIn profile PDF (no Experience, Education, Summary or Top Skills section was found). The headings must be in English.")
    identity = _find_identity(sections, owner_name)
    top_skills = [_canonical(s) for s in sections.get("top_skills", [])][:10]
    experience = _entries_by_date(sections.get("experience", []), with_company=True)
    projects = _entries_by_date(sections.get("projects", []), with_company=False)
    summary = " ".join(sections.get("summary", [])).strip()
    described_text = " ".join([summary] + [e["description"] for e in experience + projects])
    described = [t for t in technologies_in(described_text) if t not in top_skills]
    skills = [{"name": s, "how": "top_skills"} for s in top_skills] + [{"name": s, "how": "described"} for s in described]
    return {
        **identity,
        "summary": summary,
        "contact": _parse_contact(sections.get("contact", [])),
        "top_skills": top_skills,
        "skills": skills,
        "languages": sections.get("languages", []),
        "certifications": sections.get("certifications", []),
        "honors": sections.get("honors", []),
        "experience": experience,
        "education": _parse_education(sections.get("education", [])),
        "projects": projects,
        "volunteer": " ".join(sections.get("volunteer", [])).strip(),
    }


def read_profile_pdf(path: str | Path, owner_name: str = "") -> dict:
    return parse_profile(read_pdf_text(path), owner_name)
