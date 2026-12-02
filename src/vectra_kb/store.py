"""Vector store backed by ChromaDB (persistent, runs locally, no server needed)."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date
from pathlib import Path
from typing import Protocol

from .models import Chunk, Retrieved


class VectorStore(Protocol):
    def replace_all(self, chunks: Sequence[Chunk], embeddings: Sequence[Sequence[float]]) -> None:
        """Replace the entire index (idempotent full re-index)."""

    def search(
        self, embedding: Sequence[float], k: int, statuses: Sequence[str]
    ) -> list[Retrieved]: ...

    def count(self) -> int: ...


class ChromaStore:
    """Every chunk keeps doc_id, title, status, effective_date and section as Chroma metadata,
    so ``status`` can be filtered at query time. We supply our own OpenAI embeddings; Chroma is
    only used for storage and cosine nearest-neighbour search."""

    def __init__(self, path: Path | str, collection: str = "vectra_kb") -> None:
        import chromadb

        self._client = chromadb.PersistentClient(
            path=str(path),
            settings=chromadb.Settings(anonymized_telemetry=False),
        )
        self._name = collection

    def _collection(self):
        return self._client.get_or_create_collection(self._name, metadata={"hnsw:space": "cosine"})

    def replace_all(self, chunks, embeddings) -> None:
        if len(chunks) != len(embeddings):
            raise ValueError("chunks and embeddings length mismatch")
        col = self._collection()
        new_ids = [c.chunk_id for c in chunks]
        # Upsert first, then drop stale ids, so the index is never empty during a re-index.
        col.upsert(
            ids=new_ids,
            embeddings=[list(e) for e in embeddings],
            documents=[c.content for c in chunks],
            metadatas=[
                {
                    "doc_id": c.doc_id,
                    "title": c.title,
                    "status": c.status,
                    "effective_date": c.effective_date.isoformat(),
                    "section": c.section,
                }
                for c in chunks
            ],
        )
        stale = set(col.get(include=[])["ids"]) - set(new_ids)
        if stale:
            col.delete(ids=sorted(stale))

    def search(self, embedding, k, statuses) -> list[Retrieved]:
        col = self._collection()
        total = col.count()
        if total == 0:
            return []
        res = col.query(
            query_embeddings=[list(embedding)],
            n_results=min(k, total),
            where={"status": {"$in": list(statuses)}},
            include=["documents", "metadatas", "distances"],
        )
        out: list[Retrieved] = []
        for cid, doc, meta, dist in zip(
            res["ids"][0],
            res["documents"][0],
            res["metadatas"][0],
            res["distances"][0],
            strict=True,
        ):
            chunk = Chunk(
                chunk_id=cid,
                doc_id=meta["doc_id"],
                title=meta["title"],
                status=meta["status"],
                effective_date=date.fromisoformat(meta["effective_date"]),
                section=meta["section"],
                content=doc,
            )
            out.append(Retrieved(chunk, 1.0 - float(dist)))  # cosine distance -> similarity
        return out

    def count(self) -> int:
        return self._collection().count()
