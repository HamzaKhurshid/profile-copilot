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
    assert owner == {"github_username": "octocat", "name": "The Octocat", "short_name": "Octocat", "pronoun": "she", "linkedin": "https://linkedin.com/in/octo"}
    assert (tmp_path / "settings.json").exists()


def test_the_linkedin_pdf_path_is_checked_and_saved(tmp_path, monkeypatch):
    pdf = tmp_path / "My Profile.pdf"
    pdf.write_bytes(b"%PDF-1.4 fake")
    monkeypatch.setattr(setup_owner, "DATA", tmp_path)
    monkeypatch.setattr(setup_owner, "SETTINGS", tmp_path / "settings.json")
    monkeypatch.setattr(setup_owner, "read_env", lambda: {})
    monkeypatch.setattr(setup_owner, "github_get", lambda path, token="": {"login": "octocat", "name": "The Octocat", "public_repos": 8})
    owner = setup_owner.run(parse("--username", "octocat", "--pronoun", "she", "--linkedin", "https://linkedin.com/in/o", "--linkedin-pdf", f"'{tmp_path}/My\\ Profile.pdf'".replace("\\ ", " ")), assume_yes=True)
    assert owner["linkedin_pdf"] == str(pdf.resolve())


@pytest.mark.parametrize("bad", ["/no/such/file.pdf", "{tmp}", "{tmp}/notes.txt"])
def test_a_wrong_pdf_path_is_refused_with_a_plain_message(tmp_path, bad):
    (tmp_path / "notes.txt").write_text("hello")
    with pytest.raises(SystemExit) as stop:
        setup_owner.ask_pdf(bad.format(tmp=tmp_path), False)
    assert "--linkedin-pdf" in str(stop.value)


def test_the_interactive_question_gives_one_retry_then_skips(tmp_path, monkeypatch, capsys):
    answers = iter(["/nope.pdf", "/still-nope.pdf"])
    monkeypatch.setattr("builtins.input", lambda *_: next(answers))
    assert setup_owner.ask_pdf(None, True) is None
    out = capsys.readouterr().out
    assert "No file at /nope.pdf." in out and "Skipped" in out


def test_enter_skips_the_question(monkeypatch):
    monkeypatch.setattr("builtins.input", lambda *_: "")
    assert setup_owner.ask_pdf(None, True) is None
    assert setup_owner.ask_pdf(None, False) is None  # no terminal: nothing is asked


def _setup_with(tmp_path, monkeypatch, *argv):
    monkeypatch.setattr(setup_owner, "DATA", tmp_path)
    monkeypatch.setattr(setup_owner, "SETTINGS", tmp_path / "settings.json")
    monkeypatch.setattr(setup_owner, "read_env", lambda: {})
    monkeypatch.setattr(setup_owner, "github_get", lambda path, token="": {"login": "octocat", "name": "The Octocat", "public_repos": 8})
    return setup_owner.run(parse("--username", "octocat", "--linkedin", "https://linkedin.com/in/o", *argv), assume_yes=True)


def test_email_and_phone_are_not_shared_unless_asked_for(tmp_path, monkeypatch):
    assert "show_private_contact" not in _setup_with(tmp_path, monkeypatch)
    assert _setup_with(tmp_path, monkeypatch, "--show-contact")["show_private_contact"] is True
