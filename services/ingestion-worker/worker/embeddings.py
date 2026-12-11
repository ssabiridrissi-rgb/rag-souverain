"""Dense embeddings through the local Ollama server (model bge-m3 by default)."""

import logging
from typing import Protocol

import httpx

logger = logging.getLogger(__name__)


# Signale les erreurs liées à la génération des embeddings.
class EmbeddingError(RuntimeError):
    pass


# Définit l'interface commune des générateurs d'embeddings.
class Embedder(Protocol):
    dim: int

    def embed(self, texts: list[str]) -> list[list[float]]: ...


# Génère les embeddings à l'aide du serveur local Ollama.
class OllamaEmbedder:
    """Calls Ollama's /api/embed endpoint in batches."""

    def __init__(
        self,
        base_url: str,
        model: str,
        dim: int,
        batch_size: int = 16,
        timeout_s: float = 120.0,
        client: httpx.Client | None = None,
    ) -> None:
        self.model = model
        self.dim = dim
        self.batch_size = batch_size
        self._client = client or httpx.Client(base_url=base_url.rstrip("/"), timeout=timeout_s)

    def embed(self, texts: list[str]) -> list[list[float]]:
        vectors: list[list[float]] = []
        for start in range(0, len(texts), self.batch_size):
            vectors.extend(self._embed_batch(texts[start : start + self.batch_size]))
        return vectors

    def _embed_batch(self, batch: list[str]) -> list[list[float]]:
        try:
            response = self._client.post("/api/embed", json={"model": self.model, "input": batch})
            response.raise_for_status()
        except httpx.HTTPError as exc:
            raise EmbeddingError(f"Ollama embedding call failed: {exc}") from exc
        vectors = response.json().get("embeddings") or []
        if len(vectors) != len(batch):
            raise EmbeddingError(f"Expected {len(batch)} embeddings, got {len(vectors)}")
        if any(len(v) != self.dim for v in vectors):
            raise EmbeddingError(
                f"Embedding dimension mismatch: expected {self.dim}, got {len(vectors[0])}. "
                "Check EMBED_MODEL / EMBED_DIM."
            )
        return vectors

    def check(self) -> None:
        """Fail fast at startup if Ollama is unreachable or the model is not pulled."""
        try:
            tags = self._client.get("/api/tags")
            tags.raise_for_status()
        except httpx.HTTPError as exc:
            raise EmbeddingError(f"Ollama unreachable: {exc}") from exc
        names = {m.get("name", "").split(":")[0] for m in tags.json().get("models", [])}
        if self.model.split(":")[0] not in names:
            raise EmbeddingError(f"Model '{self.model}' not found in Ollama. Run: ollama pull {self.model}")
