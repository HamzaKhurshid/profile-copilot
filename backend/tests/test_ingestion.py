"""What goes into the index: secrets and private details are cut before anything is chunked or embedded."""

from app import pipeline
from app.config import Settings
from app.github.fetch import Readme, Repo
from app.pipeline import Refresher

TOKEN = "ghp_" + "a1B2c3D4e5F6g7H8i9J0k1L2m3N4o5P6q7R8"
README = f"""# Alpha-Tools

Scripts that build GPU drivers. Written in Python.

## Setup

Set `API_KEY=abcd1234efgh5678` and `DB_PASSWORD=hunter2hunter2`. A token for CI: {TOKEN}

## Contact

Questions? Mail alex.private@example.com or call +49 30 123 4567. Internal server: 192.168.1.20
"""


class FakeEmbedder:
    fingerprint = "fake"

    def embed_documents(self, texts):
        return [[0.0] for _ in texts]


class RecordingStore:
    def __init__(self):
        self.texts = []

    def ids_for_documents(self, key):
        return set()

    def add(self, ids, vectors, texts, metadatas):
        self.texts += texts

    def delete_ids(self, ids):
        pass


def test_nothing_secret_or_private_reaches_the_index(monkeypatch):
    monkeypatch.setattr(pipeline, "fetch_languages", lambda *a: {"Python": 100})
    monkeypatch.setattr(pipeline, "fetch_readme", lambda *a: Readme(README, "sha", "https://github.com/steve/Alpha-Tools/blob/main/README.md", "README.md"))
    store = RecordingStore()
    refresher = Refresher(Settings(), None, FakeEmbedder(), store, progress=lambda *_: None)
    repo = Repo(1, "Alpha-Tools", "steve", "Driver scripts, contact bob@example.org", "https://github.com/steve/Alpha-Tools", None, "Python", 0, 0, [], None, None)

    entry = refresher._repo_entry(repo, "Steve")

    everything = "\n".join(store.texts) + str(entry)
    for private in (TOKEN, "abcd1234efgh5678", "hunter2hunter2", "alex.private", "123 4567", "192.168.1.20", "bob@example.org"):
        assert private not in everything
    assert "Scripts that build GPU drivers" in everything  # the useful text is still there
