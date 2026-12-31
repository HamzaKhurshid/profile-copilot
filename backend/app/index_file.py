"""The search index as one read-only file, held in memory. The hosted version uses it instead of ChromaDB: a portfolio
has tens of chunks, not millions, and a serverless host has no lasting disk for a database."""

import json
from pathlib import Path

import numpy as np


def write_index(path: Path, fingerprint: str, items: list[dict]) -> None:
    """items: {"id", "text", "meta", "vector"}"""
    path.parent.mkdir(parents=True, exist_ok=True)
    rounded = [{**item, "vector": [round(float(x), 6) for x in item["vector"]]} for item in items]
    path.write_text(json.dumps({"fingerprint": fingerprint, "items": rounded}, ensure_ascii=False), encoding="utf-8")


class FileIndex:
    """The three methods the chat needs from VectorStore: count, search, keyword."""

    def __init__(self, path: Path, fingerprint: str):
        self.items: list[dict] = []
        if path.exists():
            data = json.loads(path.read_text(encoding="utf-8"))
            if data["fingerprint"] != fingerprint:
                raise RuntimeError(f"{path.name} was built with another search model. Run `python -m app.export_hosted` again.")
            self.items = data["items"]
        vectors = np.asarray([i["vector"] for i in self.items], dtype=np.float32).reshape(len(self.items), -1 if self.items else 0)
        self.vectors = vectors / np.maximum(np.linalg.norm(vectors, axis=1, keepdims=True), 1e-9)

    def count(self) -> int:
        return len(self.items)

    @staticmethod
    def _matches(item: dict, where: dict | None) -> bool:
        return all(item["meta"].get(key) == value for key, value in (where or {}).items())

    @staticmethod
    def _hit(item: dict, score: float) -> dict:
        return {"id": item["id"], "text": item["text"], "meta": dict(item["meta"]), "score": score}

    def search(self, vector: list[float], k: int, where: dict | None = None) -> list[dict]:
        if not self.items:
            return []
        query = np.asarray(vector, dtype=np.float32)
        scores = self.vectors @ (query / max(float(np.linalg.norm(query)), 1e-9))
        order = [int(n) for n in np.argsort(-scores) if self._matches(self.items[int(n)], where)]
        return [self._hit(self.items[n], float(scores[n])) for n in order[:k]]

    def keyword(self, term: str, k: int, where: dict | None = None) -> list[dict]:
        return [self._hit(i, 0.0) for i in self.items if term in i["text"] and self._matches(i, where)][:k]
