"""Picks the parts that differ between running on your own computer and running hosted (AI_PROVIDER)."""

from app.config import HOSTED_INDEX_FILE, Settings


def build(settings: Settings) -> tuple:
    """(embedder, language model, search index). Imports are inside: the hosted version does not install the local
    model libraries or ChromaDB, and the local version never touches Cloudflare."""
    if settings.ai_provider == "cloudflare":
        from app.cloudflare import CloudflareEmbedder, CloudflareLLM
        from app.index_file import FileIndex

        embedder = CloudflareEmbedder(settings)
        return embedder, CloudflareLLM(settings), FileIndex(HOSTED_INDEX_FILE, embedder.fingerprint)

    from app.embeddings import Embedder
    from app.llm import OllamaLLM
    from app.vectors import VectorStore

    return Embedder(settings.embedding_model, settings.embedding_batch_size), OllamaLLM(settings), VectorStore()
