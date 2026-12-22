"""The owner's own contact details, from both profiles, and the fixed reply that lists them.

The owner chose to publish them (SHOW_PRIVATE_CONTACT, on by default). Only these exact values are ever allowed through
the output filter; every other e-mail or phone number is still removed."""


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


def contact_reply(profile: dict, enabled: bool) -> str:
    owner = profile["owner"]
    name = owner.get("short_name") or owner["github_username"]
    c = owner_contacts(profile)
    lines = [f"Here is how to reach {name}:"]
    li = []
    if enabled and c["linkedin"]["emails"]:
        li.append("email " + ", ".join(c["linkedin"]["emails"]))
    if enabled and c["linkedin"]["phones"]:
        li.append("phone " + ", ".join(c["linkedin"]["phones"]))
    for link in c["linkedin"]["links"]:
        li.append(f"{link['label'] or 'link'} {link['url']}")
    if owner.get("linkedin") and not any(owner["linkedin"].rstrip("/") in l for l in li):
        li.append(f"LinkedIn {owner['linkedin']}")
    if li:
        lines.append("- On LinkedIn: " + "; ".join(li))
    gh = []
    if enabled and c["github"]["email"]:
        gh.append("email " + c["github"]["email"])
    if c["github"]["website"]:
        gh.append("website " + c["github"]["website"])
    if c["github"]["url"]:
        gh.append("profile " + c["github"]["url"])
    if gh:
        lines.append("- On GitHub: " + "; ".join(gh))
    return "\n".join(lines)
