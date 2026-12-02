"""Vercel entry point (NEW file; nothing existing is modified).

Vercel functions have no persistent disk, so ChromaDB's folder cannot be used there. This file
keeps the index in memory and builds it from kb/ when the function starts (13 small chunks, one
embedding call). It reuses all the existing code: same pipeline, same guardrails, same chat page.
"""

from __future__ import annotations

import dataclasses
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from vectra_kb.api import RateLimiter, create_app  # noqa: E402
from vectra_kb.config import Settings  # noqa: E402
from vectra_kb.factory import build_embedder, setup_logging  # noqa: E402
from vectra_kb.ingest import run_ingest  # noqa: E402
from vectra_kb.llm import OpenAIChat  # noqa: E402
from vectra_kb.models import Retrieved  # noqa: E402
from vectra_kb.pipeline import Assistant  # noqa: E402


class MemoryStore:
    """Tiny in-memory vector store (cosine similarity), same interface as ChromaStore."""

    def __init__(self) -> None:
        self._rows: list[tuple] = []

    def replace_all(self, chunks, embeddings) -> None:
        if len(chunks) != len(embeddings):
            raise ValueError("chunks and embeddings length mismatch")
        self._rows = [(c, list(e)) for c, e in zip(chunks, embeddings, strict=True)]

    def search(self, embedding, k, statuses):
        q = list(embedding)
        qn = math.sqrt(sum(x * x for x in q)) or 1.0
        scored = []
        for chunk, vec in self._rows:
            if chunk.status not in statuses:  # same status filter as the Chroma version
                continue
            vn = math.sqrt(sum(x * x for x in vec)) or 1.0
            score = sum(a * b for a, b in zip(q, vec, strict=True)) / (qn * vn)
            scored.append(Retrieved(chunk, score))
        scored.sort(key=lambda r: r.score, reverse=True)
        return scored[:k]

    def count(self) -> int:
        return len(self._rows)


def _build():
    settings = dataclasses.replace(Settings.from_env(), kb_dir=ROOT / "kb")
    setup_logging(settings.log_level)
    embedder = build_embedder(settings)
    store = MemoryStore()
    run_ingest(settings, embedder, store)  # skips KB-002 (deprecated) and KB-099 (unverified)
    chat = OpenAIChat(settings.openai_api_key, settings.chat_model, settings.request_timeout_s)
    return Assistant(settings, embedder, store, chat), settings


_assistant, _settings = _build()

# Frontend files are served by the app itself (GET / and /static/...), as in local mode.
app = create_app(lambda: (_assistant, _settings))
# Set the state directly too, so it works even if the platform does not run startup events.
app.state.assistant = _assistant
app.state.limiter = RateLimiter(_settings.rate_limit_per_min)
