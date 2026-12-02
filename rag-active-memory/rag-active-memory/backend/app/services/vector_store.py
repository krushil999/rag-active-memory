"""ChromaDB wrapper: persistent cosine-space collection of document chunks.

Chroma returns *cosine distance* (0 = identical, 2 = opposite). We convert it to a cosine
similarity (1 - distance) before comparing against thresholds, so thresholds always mean
"minimum similarity". Similarity is a relevance signal, not a probability of correctness.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path

import chromadb
from chromadb.config import Settings as ChromaSettings

logger = logging.getLogger(__name__)


@dataclass
class RetrievedChunk:
    chunk_id: str
    text: str
    document_id: str
    document_name: str
    chunk_index: int
    page_number: int | None
    content_type: str
    upload_timestamp: int
    distance: float
    similarity: float
    extra: dict = field(default_factory=dict)


def distance_to_similarity(distance: float) -> float:
    """Cosine distance -> cosine similarity, clamped to [0, 1] for display and thresholds."""
    return max(0.0, min(1.0, 1.0 - float(distance)))


class VectorStore:
    def __init__(self, persist_directory: Path | None, collection_name: str):
        if persist_directory is None:
            self._client = chromadb.EphemeralClient(settings=ChromaSettings(anonymized_telemetry=False))
        else:
            persist_directory.mkdir(parents=True, exist_ok=True)
            self._client = chromadb.PersistentClient(
                path=str(persist_directory), settings=ChromaSettings(anonymized_telemetry=False)
            )
        self.collection_name = collection_name
        self._collection = self._client.get_or_create_collection(
            collection_name,
            configuration={"hnsw": {"space": "cosine"}},
            embedding_function=None,
        )

    # ---- writes ----
    def add_chunks(self, ids: list[str], texts: list[str], embeddings: list[list[float]], metadatas: list[dict]):
        batch = 200
        for i in range(0, len(ids), batch):
            self._collection.add(
                ids=ids[i : i + batch],
                documents=texts[i : i + batch],
                embeddings=embeddings[i : i + batch],
                metadatas=metadatas[i : i + batch],
            )

    def delete_document(self, document_id: str) -> None:
        self._collection.delete(where={"document_id": document_id})

    # ---- reads ----
    def count(self, where: dict | None = None) -> int:
        if where is None:
            return self._collection.count()
        return len(self._collection.get(where=where, include=[])["ids"])

    def query(self, embedding: list[float], top_k: int, where: dict) -> list[RetrievedChunk]:
        n = max(1, min(top_k, 50))
        result = self._collection.query(
            query_embeddings=[embedding],
            n_results=n,
            where=where,
            include=["documents", "metadatas", "distances"],
        )
        out: list[RetrievedChunk] = []
        for cid, text, meta, dist in zip(
            result["ids"][0], result["documents"][0], result["metadatas"][0], result["distances"][0]
        ):
            out.append(self._to_chunk(cid, text, meta, dist))
        return out

    def get_document_chunks(self, document_id: str, owner_id: str, limit: int) -> list[RetrievedChunk]:
        """Chunks of one document in reading order (used for summaries)."""
        result = self._collection.get(
            where={"$and": [{"document_id": document_id}, {"owner_id": owner_id}]},
            include=["documents", "metadatas"],
        )
        chunks = [
            self._to_chunk(cid, text, meta, None)
            for cid, text, meta in zip(result["ids"], result["documents"], result["metadatas"])
        ]
        chunks.sort(key=lambda c: c.chunk_index)
        return chunks[:limit]

    @staticmethod
    def _to_chunk(cid: str, text: str, meta: dict, dist: float | None) -> RetrievedChunk:
        page = meta.get("page_number", -1)
        return RetrievedChunk(
            chunk_id=cid,
            text=text or "",
            document_id=meta.get("document_id", ""),
            document_name=meta.get("document_name", "Unknown document"),
            chunk_index=int(meta.get("chunk_index", 0)),
            page_number=None if page is None or int(page) < 0 else int(page),
            content_type=meta.get("content_type", ""),
            upload_timestamp=int(meta.get("upload_timestamp", 0)),
            distance=float(dist) if dist is not None else 0.0,
            similarity=distance_to_similarity(dist) if dist is not None else 1.0,
        )

    def heartbeat(self) -> bool:
        try:
            self._client.heartbeat()
            return True
        except Exception:  # pragma: no cover
            return False
