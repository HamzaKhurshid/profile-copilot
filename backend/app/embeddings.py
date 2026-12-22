"""nomic-embed-text-v1.5 through Sentence Transformers. Nomic needs a prefix: documents and queries differ."""

import threading

import numpy as np

DOCUMENT_PREFIX = "search_document: "
QUERY_PREFIX = "search_query: "
PREPROCESSING_VERSION = "nomic-prefix-v1"

# Nomic's model runs code downloaded from Hugging Face, so both repositories are fixed to reviewed versions:
# a later change there never runs on anyone's computer by itself. Update them together.
NOMIC_MODEL = "nomic-ai/nomic-embed-text-v1.5"
NOMIC_REVISION = "e9b6763023c676ca8431644204f50c2b100d9aab"
NOMIC_CODE_REVISION = "7710840340a098cfb869c4f65e87cf2b1b70caca"  # nomic-ai/nomic-bert-2048


class EmbeddingError(Exception):
    """The embedding model could not run. Always fatal: nothing can be indexed or searched without it."""


class Embedder:
    def __init__(self, model_name: str, batch_size: int = 16):
        self.model_name = model_name
        self.batch_size = batch_size
        self._model = None
        self._lock = threading.Lock()
        self.embedded = 0  # texts embedded so far (lets a refresh report what it really embedded)

    def _load(self):
        with self._lock:
            if self._model is None:
                from sentence_transformers import SentenceTransformer

                if self.model_name == NOMIC_MODEL:
                    code = {"code_revision": NOMIC_CODE_REVISION}
                    self._model = SentenceTransformer(self.model_name, trust_remote_code=True, revision=NOMIC_REVISION, model_kwargs=code, config_kwargs=dict(code))
                else:  # another model named in EMBEDDING_MODEL is never allowed to run its own code
                    self._model = SentenceTransformer(self.model_name, trust_remote_code=False)
        return self._model

    @property
    def dimension(self) -> int:
        return int(self._load().get_sentence_embedding_dimension())

    @property
    def fingerprint(self) -> str:
        """Vectors from different models, dimensions or preprocessing must never be mixed in one index."""
        return f"{self.model_name}|{PREPROCESSING_VERSION}"

    def _encode(self, texts: list[str]) -> list[list[float]]:
        try:
            vectors = self._load().encode(texts, batch_size=self.batch_size, normalize_embeddings=True, convert_to_numpy=True, show_progress_bar=False)
        except Exception as error:  # noqa: BLE001
            raise EmbeddingError(f"The embedding model {self.model_name} failed: {type(error).__name__}: {error}") from error
        return np.asarray(vectors, dtype=np.float32).tolist()

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        self.embedded += len(texts)
        return self._encode([DOCUMENT_PREFIX + t for t in texts])

    def embed_query(self, text: str) -> list[float]:
        return self._encode([QUERY_PREFIX + text])[0]
