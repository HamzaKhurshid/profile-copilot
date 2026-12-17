"""python -m app.refresh [--full]: fetch from GitHub and rebuild data/profile.json and the vector index."""

import argparse
import sys
import time

from app.config import get_settings
from app.embeddings import Embedder, EmbeddingError
from app.github.client import GitHubClient, GitHubError
from app.pipeline import Refresher
from app.vectors import VectorStore


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--full", action="store_true", help="re-fetch and re-index every repository")
    args = parser.parse_args()
    settings = get_settings()
    started = time.time()
    client = GitHubClient(settings)
    try:
        stats = Refresher(settings, client, Embedder(settings.embedding_model, settings.embedding_batch_size), VectorStore()).run(force=args.full)
    except EmbeddingError as error:
        print(f"\nEmbedding problem: {error}")
        return 1
    except GitHubError as error:
        print(f"\nGitHub problem: {error}")
        return 1
    print(f"\nDone in {time.time() - started:.0f}s with {client.requests} GitHub requests: {stats}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
