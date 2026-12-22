#!/usr/bin/env python3
"""First-run questions: who is the assistant about? Writes backend/data/settings.json (and the token to .env).

    python3 scripts/setup_owner.py                          asks the questions
    python3 scripts/setup_owner.py --username octocat --yes no questions: the other answers take their defaults

With --yes, or when no terminal is attached, nothing is asked: --username is required and the rest default.
A token can be given with --token or the GITHUB_TOKEN environment variable; only an interactive run saves one to .env.
Standard library only, so it runs before anything is installed."""

from __future__ import annotations

import argparse
import getpass
import json
import os
import re
import sys
import urllib.error
import urllib.request

from common import DATA, SETTINGS, ask, is_interactive, read_env, resolve_pdf_path, write_env

API = "https://api.github.com"
USERNAME = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})")


def github_get(path: str, token: str = ""):
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "profile-copilot"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    with urllib.request.urlopen(urllib.request.Request(API + path, headers=headers), timeout=15) as response:
        return json.load(response)


TITLES = {"the", "dr", "mr", "mrs", "ms", "mx", "prof", "sir", "eng", "engr"}


def first_name(full: str) -> str:
    """What to call someone: the first word that is not a title or an initial ("Dr. Jane Roe" is Jane)."""
    words = full.split()
    return next((w for w in words if w.rstrip(".").lower() not in TITLES and len(w.rstrip(".")) > 1), words[0] if words else "")


def add_arguments(parser: argparse.ArgumentParser) -> None:
    group = parser.add_argument_group("setup answers (only used on a first run)")
    group.add_argument("--username", help="GitHub username of the person the assistant is about")
    group.add_argument("--name", help="full name shown on the page (default: the GitHub name)")
    group.add_argument("--short-name", help="name the assistant uses (default: first name)")
    group.add_argument("--pronoun", choices=("he", "she", "they"), help="pronouns the assistant uses (default: they)")
    group.add_argument("--linkedin", help="LinkedIn link (default: the one on the GitHub profile, if any)")
    group.add_argument("--linkedin-pdf", nargs="?", const="", help="full path to your LinkedIn profile saved as PDF (LinkedIn: More > Save to PDF); adds LinkedIn answers")
    group.add_argument("--show-contact", action="store_true", help="let visitors see your e-mail and phone number (default: only links)")
    group.add_argument("--token", help="GitHub token (or set GITHUB_TOKEN); raises GitHub's limit from 60 to 5,000 requests an hour")


def ask_pdf(given: str | None, interactive: bool):
    """The saved LinkedIn PDF: from --linkedin-pdf, or asked for. The exact full path is needed; dragging the file into the
    terminal pastes it. A wrong path gets one plain message and one retry; Enter skips."""
    if given:
        path, problem = resolve_pdf_path(given)
        if path is None:
            sys.exit(f"--linkedin-pdf: {problem}")
        return path
    if not interactive:
        return None
    print("\nOptional: let the assistant also answer from your LinkedIn career details (jobs, education, skills, contact).")
    print("The link above is only a link. Your career details are read from a PDF copy of your profile:")
    print("on LinkedIn open your profile, choose More > Save to PDF, then give the full path of the downloaded file.")
    for attempt in range(2):
        raw = ask("Path of the saved LinkedIn PDF, e.g. /Users/you/Downloads/Profile.pdf (Enter to skip)", "", True)
        if not raw:
            return None
        path, problem = resolve_pdf_path(raw)
        if path:
            return path
        print(f"  {problem}" + (" Try once more, or press Enter to skip." if attempt == 0 else " Skipped; add it later with: python3 start.py --linkedin-pdf <path>"))
    return None


def run(args: argparse.Namespace, assume_yes: bool = False) -> dict:
    """Ask (or read from flags) and save the owner's answers. Returns them."""
    interactive = is_interactive(assume_yes)
    env = read_env()
    token = args.token or os.environ.get("GITHUB_TOKEN") or env.get("GITHUB_TOKEN", "")
    if interactive:
        print("\nLet's set up your portfolio assistant. Your data stays on this computer.\n")
    elif not args.username:
        sys.exit("No GitHub username. Run `python3 start.py` in a terminal to be asked, or pass --username <name>.")

    username = (args.username or "").lstrip("@")
    while True:
        if not username:
            username = ask("What is your GitHub username", "", interactive).lstrip("@")
        if not USERNAME.fullmatch(username or ""):
            if not interactive:
                sys.exit(f"'{username}' does not look like a GitHub username (letters, digits and hyphens).")
            print("  That doesn't look like a GitHub username (letters, digits and hyphens).")
            username = ""
            continue
        try:
            user = github_get(f"/users/{username}", token)
            break
        except urllib.error.HTTPError as error:
            if error.code == 404:
                message = "GitHub doesn't know that user."
            elif error.code in (401, 403, 429):
                message = "GitHub is limiting requests without a token (or rejected the one given)."
                if interactive:
                    print(f"  {message}")
                    print("  Create one at https://github.com/settings/tokens/new (no scopes needed), then paste it here.")
                    token = getpass.getpass("  GitHub token (hidden): ").strip()
                    if token:
                        env["GITHUB_TOKEN"] = token
                        write_env(env)
                        print("  Saved to .env (readable only by you). Trying again.")
                    continue
            else:
                message = f"GitHub answered {error.code}."
            if not interactive:
                sys.exit(f"{message} Check --username and --token.")
            print(f"  {message} Try again.")
            username = ""
        except OSError:
            if not interactive:
                sys.exit("Could not reach GitHub. Check your connection.")
            print("  Could not reach GitHub. Check your connection and try again.")
            username = ""
    print(f"  Found {user.get('name') or user['login']} (@{user['login']}), {user.get('public_repos', 0)} public repositories.\n")

    github_name = (user.get("name") or "").strip()
    first = first_name(github_name or user["login"])
    short_name = args.short_name or ask("What name should the assistant call you", first, interactive)
    full_name = args.name or ask("Your full name (shown on the portfolio)", github_name or short_name, interactive)
    pronoun = args.pronoun or ""
    while pronoun not in ("he", "she", "they"):
        pronoun = ask("Which pronouns should it use: he, she or they", "they", interactive).lower()

    linkedin = args.linkedin or ""
    if not linkedin:
        try:
            for account in github_get(f"/users/{user['login']}/social_accounts", token):
                if "linkedin.com" in account.get("url", ""):
                    linkedin = account["url"]
                    print(f"  Your GitHub profile already links your LinkedIn page: {linkedin}")
        except (urllib.error.HTTPError, OSError):
            pass
    if not linkedin:
        linkedin = ask("Your LinkedIn profile link (press Enter to skip)", "", interactive)
    if linkedin and not linkedin.startswith("http"):
        linkedin = "https://" + linkedin

    pdf = ask_pdf(args.linkedin_pdf, interactive)

    show_contact = args.show_contact
    if interactive and not show_contact:
        print("\nYour GitHub and LinkedIn data may include your e-mail address and phone number. Anyone who can open the chat could read them.")
        show_contact = ask("Let the assistant give them to visitors? (y/N)", "n", True).lower().startswith("y")

    if interactive and not token:
        print("\nA GitHub token is optional. Without one GitHub allows 60 requests an hour, which is enough for a first run.")
        token = getpass.getpass("GitHub token (press Enter to skip): ").strip()
        if token:
            env["GITHUB_TOKEN"] = token
            write_env(env)
            print("  Saved to .env (readable only by you).")

    owner = {"github_username": user["login"], "name": full_name, "short_name": short_name, "pronoun": pronoun, "linkedin": linkedin}
    if pdf:
        owner["linkedin_pdf"] = str(pdf)
    if show_contact:
        owner["show_private_contact"] = True
    DATA.mkdir(exist_ok=True)
    SETTINGS.write_text(json.dumps(owner, indent=2))
    print("Saved the answers to backend/data/settings.json.")
    return owner


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    add_arguments(parser)
    parser.add_argument("--yes", action="store_true", help="never ask; use defaults for anything not given")
    args = parser.parse_args()
    run(args, args.yes)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (EOFError, KeyboardInterrupt):
        print("\nStopped. Nothing was saved.")
        sys.exit(130)
