"""The owner's own contact details, from both profiles, and the fixed reply that lists them.

The owner chose to publish them (asked at setup, off unless they say yes; SHOW_PRIVATE_CONTACT overrides). Only these exact values are ever allowed through
the output filter; every other e-mail or phone number is still removed."""

import re


def owner_contacts(profile: dict) -> dict:
    gh = profile.get("github") or {}
    ln = profile.get("linkedin") or {}
    contact = ln.get("contact") or {}
    return {
        "linkedin": {"emails": contact.get("emails", []), "phones": contact.get("phones", []), "links": contact.get("links", [])},
        "github": {"email": gh.get("email") or "", "website": gh.get("website") or "", "url": gh.get("url") or ""},
    }


def allowed_values(profile: dict, enabled: bool) -> list[str]:
    """E-mail addresses and phone numbers the output filter must leave alone."""
    if not enabled:
        return []
    c = owner_contacts(profile)
    return [v for v in [*c["linkedin"]["emails"], *c["linkedin"]["phones"], c["github"]["email"]] if v]


def _same_link(url: str) -> str:
    return re.sub(r"^https?://(www\.)?", "", url.strip(), flags=re.I).rstrip("/").lower()


def contact_reply(profile: dict, enabled: bool) -> str:
    """One line per detail, however many profiles give it."""
    owner = profile["owner"]
    name = owner.get("short_name") or owner["github_username"]
    c = owner_contacts(profile)
    li, gh = c["linkedin"], c["github"]
    lines = [f"Here is how to reach {name}:"]

    if enabled:
        emails: dict[str, tuple[str, list[str]]] = {}
        for value, source in [*((e, "LinkedIn") for e in li["emails"]), (gh["email"], "GitHub")]:
            if value:
                emails.setdefault(value.lower(), (value, []))[1].append(source)
        lines += [f"- **Email:** {value} ({' and '.join(sources)})" for value, sources in emails.values()]
        lines += [f"- **Phone:** {phone} (LinkedIn)" for phone in li["phones"]]

    profiles = {"LinkedIn": owner.get("linkedin") or "", "GitHub": gh["url"]}
    others: dict[str, tuple[str, str, list[str]]] = {}
    for url, label, source in [*((l["url"], l["label"], "LinkedIn") for l in li["links"]), (gh["website"], "", "GitHub")]:
        key = _same_link(url)
        if not key or key == "linkedin.com/in":
            continue
        if key.startswith("linkedin.com/in/"):
            profiles["LinkedIn"] = profiles["LinkedIn"] or url
        elif key != _same_link(gh["url"]):
            others.setdefault(key, (label or "Website", url, []))[2].append(source)
    lines += [f"- **{label}:** {url.rstrip('/')}" for label, url in profiles.items() if url]
    lines += [f"- **{label}:** {url.rstrip('/')} ({' and '.join(sources)})" for label, url, sources in others.values()]
    return "\n".join(lines)
