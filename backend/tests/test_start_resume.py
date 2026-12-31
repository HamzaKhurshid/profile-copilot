"""A setup stopped halfway (GitHub's hourly limit) is saved as "partial": the next plain start must continue it."""

import argparse
import json
import subprocess

import pytest

import start
from app import pipeline
from app.config import Settings
from app.github.client import GitHubError
from app.github.fetch import Repo
from app.pipeline import Refresher


@pytest.fixture
def run(tmp_path, monkeypatch):
    """run(profile, fetch_code) prepares with that saved data and returns (exit code, modules started)."""

    def _run(profile, fetch_code=0, provider="ollama", **flags):
        started = []

        def fake_run(command, **_):
            module = command[command.index("-m") + 1]
            started.append(module)
            return subprocess.CompletedProcess(command, fetch_code if module == "app.refresh" else 0)

        monkeypatch.setattr(start, "DATA", tmp_path)
        monkeypatch.setattr(start, "SETTINGS", tmp_path / "settings.json")
        monkeypatch.setattr(start, "ensure_venv", lambda: None)
        monkeypatch.setattr(start, "ollama_ready", lambda interactive: True)
        monkeypatch.setattr(start, "merged_env", lambda: {"AI_PROVIDER": provider})
        monkeypatch.setattr(start.subprocess, "run", fake_run)
        (tmp_path / "settings.json").write_text("{}")
        (tmp_path / "hosted-index.json").write_text("{}")
        (tmp_path / "profile.json").write_text(json.dumps({"embedding": {"schema": start.INDEX_SCHEMA}, **profile}))
        args = argparse.Namespace(**{"yes": True, "build_only": False, "linkedin_pdf": None, **flags})
        return start.prepare(args), started

    return _run


def test_an_interrupted_setup_is_continued(run, capsys):
    assert run({"partial": True, "repositories": []}) == (0, ["app.refresh"])
    assert "continuing" in capsys.readouterr().out.lower()


def test_finished_data_is_not_fetched_again(run):
    assert run({"repositories": [{"id": 1}]}) == (0, [])


def test_when_continuing_fails_the_app_still_starts_with_what_was_fetched(run, capsys):
    assert run({"partial": True, "repositories": [{"id": 1}]}, fetch_code=1) == (0, ["app.refresh"])
    assert "1 repository" in capsys.readouterr().out


def test_when_continuing_fails_and_nothing_was_fetched_it_stops(run):
    assert run({"partial": True, "repositories": []}, fetch_code=1) == (1, ["app.refresh"])


def test_build_only_still_reports_the_failure(run):
    assert run({"partial": True, "repositories": [{"id": 1}]}, fetch_code=1, build_only=True) == (1, ["app.refresh"])


def test_the_online_index_is_rebuilt_after_a_failed_continue(run):
    """The failed attempt may have added repositories, so the old index no longer matches."""
    assert run({"partial": True, "repositories": [{"id": 1}]}, fetch_code=1, provider="cloudflare") == (0, ["app.refresh", "app.export_hosted"])


def test_a_repository_missing_from_the_index_is_fetched_even_if_unchanged(monkeypatch):
    """An interrupted full rebuild keeps the old entries in profile.json, but their text is gone from the index."""
    repos = [Repo(i, f"repo{i}", "tester", None, f"https://github.com/tester/repo{i}", None, "Python", 0, 0, [], None, "2026-01-02") for i in (1, 2)]
    entries = [
        {"id": r.id, "name": r.name, "description": None, "topics": [], "stars": 0, "forks": 0, "primary_language": "Python", "indexed_pushed_at": "2026-01-02", "error": None, "languages": {}}
        for r in repos
    ]

    class Store:
        def count(self):
            return 1

        def repo_ids(self):
            return {1}

    class Embedder:
        fingerprint = "fake"

    saved = {"owner": {"github_username": "tester"}, "partial": True, "repositories": entries, "embedding": {"schema": start.INDEX_SCHEMA, "fingerprint": "fake"}}
    monkeypatch.setattr(pipeline, "load_owner", lambda: {"github_username": "tester"})
    monkeypatch.setattr(pipeline, "read_profile", lambda: saved)
    monkeypatch.setattr(pipeline, "fetch_profile", lambda *a: None)
    monkeypatch.setattr(pipeline, "fetch_repositories", lambda *a: (repos, 0))
    fetched = []

    def fetch(self, repo, owner_name):
        fetched.append(repo.name)
        raise GitHubError("stop here")

    monkeypatch.setattr(Refresher, "_repo_entry", fetch)
    monkeypatch.setattr(Refresher, "_save_partial", lambda *a: None)
    with pytest.raises(GitHubError, match="stop here"):
        Refresher(Settings(), None, Embedder(), Store(), progress=lambda *_: None).run()
    assert fetched == ["repo2"]
