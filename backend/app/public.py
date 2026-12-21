"""The small public view of the profile that the web page needs: who the assistant is about and where to reach them.
Nothing else from data/profile.json leaves the API through this."""

PRONOUNS = {"he": ("him", "his"), "she": ("her", "her"), "they": ("them", "their")}

FALLBACK = {
    "name": "this developer",
    "full_name": "this developer",
    "heading_object": "them",
    "heading_possessive": "their",
    "contact_label": "GitHub",
    "contact_url": "",
}


def public_profile(profile: dict | None) -> dict:
    """Build the page's profile from data/profile.json. With no profile yet, return neutral text instead of failing."""
    if not profile:
        return dict(FALLBACK)
    owner = profile.get("owner") or {}
    github = profile.get("github") or {}
    heading_object, heading_possessive = PRONOUNS.get(owner.get("pronoun"), PRONOUNS["they"])
    name = owner.get("short_name") or github.get("name") or github.get("username") or FALLBACK["name"]
    linkedin = owner.get("linkedin") or ""
    return {
        "name": name,
        "full_name": owner.get("name") or name,
        "heading_object": heading_object,
        "heading_possessive": heading_possessive,
        "contact_label": "LinkedIn" if linkedin else "GitHub",
        "contact_url": linkedin or github.get("url") or "",
    }
