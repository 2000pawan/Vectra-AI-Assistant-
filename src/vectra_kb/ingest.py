"""Ingestion: load KB -> filter by status -> chunk -> embed -> write to the vector store."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field

from .config import Settings
from .kb_loader import chunk_document, load_documents
from .llm import Embedder
from .store import VectorStore

log = logging.getLogger("vectra_kb")


@dataclass
class IngestReport:
    indexed: dict[str, int] = field(default_factory=dict)  # doc_id -> chunk count
    skipped: dict[str, str] = field(default_factory=dict)  # doc_id -> reason

    def render(self) -> str:
        lines = ["Indexed:"]
        lines += [f"  {d}: {n} chunk(s)" for d, n in self.indexed.items()]
        lines.append("Skipped:")
        lines += [f"  {d}: {why}" for d, why in self.skipped.items()] or ["  (none)"]
        return "\n".join(lines)


def run_ingest(settings: Settings, embedder: Embedder, store: VectorStore) -> IngestReport:
    report = IngestReport()
    chunks = []
    for doc in load_documents(settings.kb_dir):
        if doc.status not in settings.kb_statuses:
            why = f"status={doc.status}"
            if doc.superseded_by:
                why += f" (superseded by {doc.superseded_by})"
            report.skipped[doc.doc_id] = why
            continue
        doc_chunks = chunk_document(doc, settings.chunk_max_chars)
        report.indexed[doc.doc_id] = len(doc_chunks)
        chunks.extend(doc_chunks)
    if not chunks:
        raise RuntimeError("Nothing to index: no KB article matched KB_STATUSES")
    embeddings = embedder.embed([c.content for c in chunks])
    store.replace_all(chunks, embeddings)  # full, atomic re-index keeps the DB in sync with the KB
    log.info("ingested %d chunks from %d documents", len(chunks), len(report.indexed))
    return report
