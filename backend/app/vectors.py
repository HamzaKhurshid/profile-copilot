"""ChromaDB in a local folder: one collection of README and summary chunks, searched by meaning (cosine)."""

import chromadb
from chromadb.config import Settings as ChromaSettings

from app.config import CHROMA_DIR

COLLECTION = "portfolio_knowledge"
SOURCES = ("github", "linkedin")  # every chunk says where it came from; there is no default


class VectorStore:
    def __init__(self, path=CHROMA_DIR):
        path.mkdir(parents=True, exist_ok=True)
        self.client = chromadb.PersistentClient(path=str(path), settings=ChromaSettings(anonymized_telemetry=False))
        self.collection = self.client.get_or_create_collection(COLLECTION, metadata={"hnsw:space": "cosine"})

    def count(self) -> int:
        return self.collection.count()

    def ids(self) -> set[str]:
        return set(self.collection.get(include=[])["ids"])

    def add(self, ids: list[str], vectors: list[list[float]], texts: list[str], metadatas: list[dict]) -> None:
        for meta in metadatas:
            if meta.get("source") not in SOURCES:
                raise ValueError(f"Every chunk needs a source label {SOURCES}, got {meta.get('source')!r}")
        for start in range(0, len(ids), 200):
            end = start + 200
            self.collection.upsert(ids=ids[start:end], embeddings=vectors[start:end], documents=texts[start:end], metadatas=metadatas[start:end])

    def delete_ids(self, ids: list[str]) -> None:
        for start in range(0, len(ids), 200):
            self.collection.delete(ids=ids[start : start + 200])

    def repo_ids(self) -> set[int]:
        """Every repository id that has chunks stored (-1 is the profile itself)."""
        return {m["repo_id"] for m in self.collection.get(include=["metadatas"])["metadatas"]}

    def ids_for_repo(self, repo_id: int) -> set[str]:
        return set(self.collection.get(where={"repo_id": repo_id}, include=[])["ids"])

    def delete_repository(self, repo_id: int) -> None:
        self.collection.delete(where={"repo_id": repo_id})

    def ids_for_documents(self, document_key: str) -> set[str]:
        return set(self.collection.get(where={"document": document_key}, include=[])["ids"])

    def search(self, vector: list[float], k: int, where: dict | None = None) -> list[dict]:
        if self.count() == 0:
            return []
        result = self.collection.query(query_embeddings=[vector], n_results=min(k, self.count()), where=where, include=["documents", "metadatas", "distances"])
        return [
            {"id": i, "text": d, "meta": m, "score": 1.0 - dist}
            for i, d, m, dist in zip(result["ids"][0], result["documents"][0], result["metadatas"][0], result["distances"][0], strict=True)
        ]

    def keyword(self, term: str, k: int, where: dict | None = None) -> list[dict]:
        """Chunks whose text contains `term` exactly (case-sensitive substring). Finds names meaning-search can miss."""
        result = self.collection.get(where=where, where_document={"$contains": term}, limit=k, include=["documents", "metadatas"])
        return [{"id": i, "text": d, "meta": m, "score": 0.0} for i, d, m in zip(result["ids"], result["documents"], result["metadatas"], strict=True)]

    def reset(self) -> None:
        self.client.delete_collection(COLLECTION)
        self.collection = self.client.get_or_create_collection(COLLECTION, metadata={"hnsw:space": "cosine"})

    def get_meta(self, key: str) -> str | None:
        return (self.collection.metadata or {}).get(key)

    def set_meta(self, key: str, value: str) -> None:
        self.collection.modify(metadata={**{k: v for k, v in (self.collection.metadata or {}).items() if k != "hnsw:space"}, key: value})
