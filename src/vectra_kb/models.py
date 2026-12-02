from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from pathlib import Path


@dataclass(frozen=True)
class Document:
    doc_id: str
    title: str
    status: str
    effective_date: date
    owner: str
    body: str
    source: Path
    superseded_by: str | None = None
    supersedes: str | None = None


@dataclass(frozen=True)
class Chunk:
    chunk_id: str
    doc_id: str
    title: str
    status: str
    effective_date: date
    section: str
    content: str  # text that is embedded AND shown to the LLM


@dataclass(frozen=True)
class Retrieved:
    chunk: Chunk
    score: float  # cosine similarity, higher is better
