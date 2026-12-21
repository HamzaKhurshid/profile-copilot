#!/usr/bin/env python3
"""First-run questions: who is the assistant about? Writes backend/data/settings.json (and the token to .env).

    python3 scripts/setup_owner.py                          asks the questions
    python3 scripts/setup_owner.py --username octocat --yes no questions: the other answers take their defaults

With --yes, or when no terminal is attached, nothing is asked: --username is required and the rest default.
A token can be given with --token or the GITHUB_TOKEN environment variable; only an interactive run saves one to .env.
Standard library only, so it runs before anything is installed."""

import argparse
import getpass
import json
import os
import re
import sys
import urllib.error
import urllib.request

from common import DATA, SETTINGS, ask, is_interactive, read_env, write_env

API = "https://api.github.com"
USERNAME = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})")


def github_get(path: str, token: str = ""):
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "profile-copilot"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    with urllib.request.urlopen(urllib.request.Request(API + path, headers=headers), timeout=15) as response:
        return json.load(response)


def add_arguments(parser: argparse.ArgumentParser) -> None:
    group = parser.add_argument_group("setup answers (only used on a first run)")
    group.add_argument("--username", help="GitHub username of the person the assistant is about")
    group.add_argument("--name", help="full name shown on the page (default: the GitHub name)")
    group.add_argument("--short-name", help="name the assistant uses (default: first name)")
    group.add_argument("--pronoun", choices=("he", "she", "they"), help="pronouns the assistant uses (default: they)")
    group.add_argument("--linkedin", help="LinkedIn link (default: the one on the GitHub profile, if any)")
    group.add_argument("--token", help="GitHub token (or set GITHUB_TOKEN); raises GitHub's limit from 60 to 5,000 requests an hour")


def run(args: argparse.Namespace, assume_yes: bool = False) -> dict:
    """Ask (or read from flags) and save the owner's answers. Returns them."""
    interactive = is_interactive(assume_yes)
    env = read_env()
    token = args.token or os.environ.get("GITHUB_TOKEN") or env.get("GITHUB_TOKEN", "")
    if interactive:
        print("\nLet's set up your portfolio assistant. Nothing leaves this computer except calls to GitHub.\n")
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

    first = (user.get("name") or user["login"]).split()[0]
    short_name = args.short_name or ask("What name should the assistant call you", first, interactive)
    full_name = args.name or ask("Your full name (shown on the portfolio)", user.get("name") or short_name, interactive)
    pronoun = args.pronoun or ""
    while pronoun not in ("he", "she", "they"):
        pronoun = ask("Which pronouns should it use: he, she or they", "they", interactive).lower()

    linkedin = args.linkedin or ""
    if not linkedin:
        try:
            for account in github_get(f"/users/{user['login']}/social_accounts", token):
                if "linkedin.com" in account.get("url", ""):
                    linkedin = account["url"]
                    print(f"  Your GitHub profile already links LinkedIn: {linkedin}")
        except (urllib.error.HTTPError, OSError):
            pass
    if not linkedin:
        linkedin = ask("Your LinkedIn profile link (press Enter to skip)", "", interactive)
    if linkedin and not linkedin.startswith("http"):
        linkedin = "https://" + linkedin

    if interactive and not token:
        print("\nA GitHub token is optional. Without one GitHub allows 60 requests an hour, which is enough for a first run.")
        token = getpass.getpass("GitHub token (press Enter to skip): ").strip()
        if token:
            env["GITHUB_TOKEN"] = token
            write_env(env)
            print("  Saved to .env (readable only by you).")

    owner = {"github_username": user["login"], "name": full_name, "short_name": short_name, "pronoun": pronoun, "linkedin": linkedin}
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
