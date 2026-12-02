"""Embedding providers behind one small interface.

- sentence_transformers (default): local and free; downloads the model on first use.
- gemini: Gemini embedding API (useful when the local model cannot be downloaded).
- hash: deterministic bag-of-words hashing, for tests only. It is not a semantic model.

All providers return L2-normalised vectors, and the vector store uses cosine distance.
"""

from __future__ import annotations

import hashlib
import logging
import math
import re
import threading
from abc import ABC, abstractmethod

logger = logging.getLogger(__name__)


class EmbeddingError(RuntimeError):
    pass


def _normalise(vec: list[float]) -> list[float]:
    norm = math.sqrt(sum(v * v for v in vec)) or 1.0
    return [v / norm for v in vec]


class EmbeddingProvider(ABC):
    name: str
    model: str

    @abstractmethod
    def embed_documents(self, texts: list[str]) -> list[list[float]]: ...

    @abstractmethod
    def embed_query(self, text: str) -> list[float]: ...

    @property
    def collection_key(self) -> str:
        """Identifies the vector space, so different models never share a collection."""
        digest = hashlib.sha1(f"{self.name}:{self.model}".encode()).hexdigest()[:10]
        return f"chunks-{self.name.replace('_', '-')}-{digest}"

    def status(self) -> dict:
        return {"provider": self.name, "model": self.model, "ready": True}


class SentenceTransformerEmbeddings(EmbeddingProvider):
    name = "sentence_transformers"

    def __init__(self, model: str):
        self.model = model
        self._model = None
        self._lock = threading.Lock()
        self._error: str | None = None

    def _load(self):
        if self._model is None:
            with self._lock:
                if self._model is None:
                    try:
                        from sentence_transformers import SentenceTransformer

                        self._model = SentenceTransformer(self.model)
                    except Exception as exc:
                        self._error = str(exc)
                        raise EmbeddingError(
                            f"Could not load the local embedding model '{self.model}'. "
                            "Check your internet connection for the first download, or set "
                            f"EMBEDDING_PROVIDER=gemini. Details: {exc}"
                        ) from exc
        return self._model

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        model = self._load()
        vectors = model.encode(texts, normalize_embeddings=True, batch_size=32, show_progress_bar=False)
        return [v.tolist() for v in vectors]

    def embed_query(self, text: str) -> list[float]:
        return self.embed_documents([text])[0]

    def status(self) -> dict:
        return {
            "provider": self.name,
            "model": self.model,
            "ready": self._error is None,
            "loaded": self._model is not None,
            "detail": self._error or ("Loaded" if self._model else "Loads on first use"),
        }


class GeminiEmbeddings(EmbeddingProvider):
    name = "gemini"
    _BATCH = 50

    def __init__(self, api_key: str, model: str):
        if not api_key:
            raise EmbeddingError("EMBEDDING_PROVIDER=gemini requires GEMINI_API_KEY.")
        from google import genai

        self.model = model
        self._client = genai.Client(api_key=api_key)

    def _embed(self, texts: list[str], task_type: str) -> list[list[float]]:
        from google.genai import types

        out: list[list[float]] = []
        for start in range(0, len(texts), self._BATCH):
            batch = texts[start : start + self._BATCH]
            try:
                result = self._client.models.embed_content(
                    model=self.model,
                    contents=batch,
                    config=types.EmbedContentConfig(task_type=task_type, output_dimensionality=768),
                )
            except Exception as exc:
                raise EmbeddingError(f"Gemini embedding request failed: {exc}") from exc
            out.extend(_normalise(list(e.values)) for e in result.embeddings)
        return out

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return self._embed(texts, "RETRIEVAL_DOCUMENT")

    def embed_query(self, text: str) -> list[float]:
        return self._embed([text], "RETRIEVAL_QUERY")[0]


_TOKEN = re.compile(r"[a-z0-9]+")


class HashEmbeddings(EmbeddingProvider):
    """Deterministic, dependency-free embeddings for automated tests."""

    name = "hash"

    def __init__(self, dim: int = 256):
        self.model = f"hash-{dim}"
        self.dim = dim

    def _vec(self, text: str) -> list[float]:
        vec = [0.0] * self.dim
        for tok in _TOKEN.findall(text.lower()):
            h = int(hashlib.md5(tok.encode()).hexdigest(), 16)
            vec[h % self.dim] += 1.0
        return _normalise(vec)

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self._vec(t) for t in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._vec(text)


def build_embedding_provider(settings) -> EmbeddingProvider:
    provider = settings.embedding_provider
    if provider == "sentence_transformers":
        return SentenceTransformerEmbeddings(settings.embedding_model)
    if provider == "gemini":
        return GeminiEmbeddings(settings.gemini_api_key, settings.gemini_embedding_model)
    if provider == "hash":
        return HashEmbeddings()
    raise EmbeddingError(f"Unknown EMBEDDING_PROVIDER '{provider}'")


def cosine(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b))
