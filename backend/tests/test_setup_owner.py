import argparse

import pytest

import setup_owner


def parse(*argv):
    parser = argparse.ArgumentParser()
    setup_owner.add_arguments(parser)
    return parser.parse_args(argv)


def test_without_a_terminal_a_username_is_required(monkeypatch):
    with pytest.raises(SystemExit) as stop:
        setup_owner.run(parse(), assume_yes=True)
    assert "--username" in str(stop.value)


def test_a_malformed_username_is_rejected_without_asking(monkeypatch):
    with pytest.raises(SystemExit) as stop:
        setup_owner.run(parse("--username", "not a name!"), assume_yes=True)
    assert "does not look like" in str(stop.value)


def test_flags_fill_every_answer_and_nothing_is_asked(tmp_path, monkeypatch):
    monkeypatch.setattr(setup_owner, "DATA", tmp_path)
    monkeypatch.setattr(setup_owner, "SETTINGS", tmp_path / "settings.json")
    monkeypatch.setattr(setup_owner, "read_env", lambda: {})
    monkeypatch.setattr(setup_owner, "github_get", lambda path, token="": {"login": "octocat", "name": "The Octocat", "public_repos": 8})
    monkeypatch.setattr("builtins.input", lambda *_: pytest.fail("a question was asked"))
    owner = setup_owner.run(parse("--username", "octocat", "--pronoun", "she", "--linkedin", "linkedin.com/in/octo"), assume_yes=True)
    assert owner == {"github_username": "octocat", "name": "The Octocat", "short_name": "The", "pronoun": "she", "linkedin": "https://linkedin.com/in/octo"}
    assert (tmp_path / "settings.json").exists()
