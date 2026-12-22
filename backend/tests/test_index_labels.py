"""Every chunk says which source it came from, the LinkedIn import indexes sensible documents, and old indexes are noticed."""

import sys
from pathlib import Path

import pytest
from linkedin_sample import SAMPLE, make_pdf

from app.config import Settings
from app.knowledge.store import INDEX_SCHEMA
from app.linkedin.parse import parse_profile
from app.pipeline import LINKEDIN_REPO_ID, Refresher
from app.vectors import VectorStore

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import common  # noqa: E402


def test_the_launcher_and_the_backend_agree_on_the_index_version():
    assert common.INDEX_SCHEMA == INDEX_SCHEMA


def test_the_store_refuses_a_chunk_without_a_source(tmp_path):
    store = VectorStore(tmp_path / "chroma")
    with pytest.raises(ValueError, match="source label"):
        store.add(["a"], [[0.1, 0.2]], ["text"], [{"repo_id": 1}])
    store.add(["a"], [[0.1, 0.2]], ["text"], [{"repo_id": 1, "source": "github"}])
    assert store.count() == 1


class FakeEmbedder:
    fingerprint = "fake"

    def embed_documents(self, texts):
        return [[0.1, 0.2] for _ in texts]


class MemoryStore:
    def __init__(self):
        self.rows = {}

    def ids_for_documents(self, key):
        return {i for i, (_, m) in self.rows.items() if m["document"] == key}

    def ids_for_repo(self, repo_id):
        return {i for i, (_, m) in self.rows.items() if m["repo_id"] == repo_id}

    def add(self, ids, vectors, texts, metadatas):
        for i, t, m in zip(ids, texts, metadatas, strict=True):
            self.rows[i] = (t, m)

    def delete_ids(self, ids):
        for i in ids:
            self.rows.pop(i, None)


def refresher():
    store = MemoryStore()
    return Refresher(Settings(), None, FakeEmbedder(), store, progress=lambda *_: None), store


OWNER = {"github_username": "sam", "short_name": "Sam", "linkedin": "https://www.linkedin.com/in/samexample"}


def test_linkedin_documents_are_labelled_and_the_contact_block_is_never_indexed():
    r, store = refresher()
    r._index_linkedin(parse_profile(SAMPLE, "Sam Example"), OWNER)
    metas = [m for _, m in store.rows.values()]
    assert metas and all(m["source"] == "linkedin" and m["repo_id"] == LINKEDIN_REPO_ID for m in metas)
    kinds = sorted({m["doc_type"] for m in metas})
    assert kinds == ["linkedin_about", "linkedin_education", "linkedin_experience", "linkedin_other", "linkedin_project", "linkedin_skills"]
    assert sum(m["doc_type"] == "linkedin_experience" for m in metas) == 3  # one chunk per job
    everything = " ".join(t for t, _ in store.rows.values())
    assert "sam.example@mail.test" not in everything and "7700" not in everything
    assert "Principal Software Engineer at Acme Labs" in everything


def test_a_job_removed_from_the_pdf_leaves_no_chunk_behind():
    r, store = refresher()
    ln = parse_profile(SAMPLE, "Sam Example")
    r._index_linkedin(ln, OWNER)
    ln["experience"] = ln["experience"][:1]
    r._index_linkedin(ln, OWNER)
    assert sum(m["doc_type"] == "linkedin_experience" for _, m in store.rows.values()) == 1
    assert "Globex" not in " ".join(t for t, _ in store.rows.values())


def test_an_unlabelled_document_cannot_be_indexed():
    r, _ = refresher()
    with pytest.raises(ValueError):
        r._index("x", [], {"repo_id": 1})


def test_the_pdf_is_imported_once_and_kept_when_it_goes_missing(tmp_path):
    pdf = make_pdf(tmp_path / "Profile.pdf", SAMPLE.splitlines())
    r, store = refresher()
    owner = {**OWNER, "name": "Sam Example", "linkedin_pdf": str(pdf)}
    first = r._linkedin(owner, {}, False)
    assert first["name"] == "Sam Example" and first["source_sha"] and len(first["experience"]) == 3
    count = len(store.rows)
    assert r._linkedin(owner, {"linkedin": first}, False) is first  # same file: nothing re-read
    assert len(store.rows) == count
    pdf.unlink()
    assert r._linkedin(owner, {"linkedin": first}, False) is first  # file moved away: what was imported stays


def test_a_bad_pdf_keeps_the_previous_import_and_says_why(tmp_path):
    said = []
    store = MemoryStore()
    r = Refresher(Settings(), None, FakeEmbedder(), store, progress=said.append)
    scanned = make_pdf(tmp_path / "scan.pdf", ["x"])
    assert r._linkedin({**OWNER, "linkedin_pdf": str(scanned)}, {}, False) is None
    assert any("no readable text" in line for line in said)


def test_removing_the_pdf_removes_its_chunks():
    r, store = refresher()
    r._index_linkedin(parse_profile(SAMPLE, "Sam Example"), OWNER)
    assert store.rows
    assert r._linkedin(OWNER, {}, False) is None and not store.rows


def test_an_import_made_by_an_older_parser_is_read_again(tmp_path):
    r, _ = refresher()
    owner = {**OWNER, "linkedin_pdf": str(make_pdf(tmp_path / "me.pdf", SAMPLE.splitlines()))}
    first = r._linkedin(owner, {}, False)
    older = {k: v for k, v in first.items() if k != "parser"}
    assert r._linkedin(owner, {"linkedin": older}, False) is not older
