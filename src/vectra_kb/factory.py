from __future__ import annotations

import logging

from .config import Settings
from .llm import OpenAIChat, OpenAIEmbedder
from .pipeline import Assistant
from .store import ChromaStore


def setup_logging(level: str) -> None:
    logging.basicConfig(
        level=getattr(logging, level, logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    # Keep request URLs and vendor noise out of the logs.
    for noisy in ("httpx", "chromadb", "httpcore"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


def build_embedder(settings: Settings) -> OpenAIEmbedder:
    return OpenAIEmbedder(
        settings.openai_api_key, settings.embedding_model, settings.request_timeout_s
    )


def build_store(settings: Settings) -> ChromaStore:
    return ChromaStore(settings.chroma_path, settings.chroma_collection)


def build_assistant(settings: Settings | None = None) -> Assistant:
    settings = settings or Settings.from_env()
    setup_logging(settings.log_level)
    return Assistant(
        settings,
        build_embedder(settings),
        build_store(settings),
        OpenAIChat(settings.openai_api_key, settings.chat_model, settings.request_timeout_s),
    )
