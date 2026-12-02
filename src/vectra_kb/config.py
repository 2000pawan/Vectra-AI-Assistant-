"""Environment-driven configuration. All tunables live here, none are hard-coded elsewhere."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv


class ConfigError(RuntimeError):
    """Raised when configuration is missing or invalid."""


def _int(name: str, default: int, lo: int, hi: int) -> int:
    raw = os.environ.get(name, str(default))
    try:
        value = int(raw)
    except ValueError as exc:
        raise ConfigError(f"{name} must be an integer, got {raw!r}") from exc
    if not lo <= value <= hi:
        raise ConfigError(f"{name} must be between {lo} and {hi}, got {value}")
    return value


def _float(name: str, default: float, lo: float, hi: float) -> float:
    raw = os.environ.get(name, str(default))
    try:
        value = float(raw)
    except ValueError as exc:
        raise ConfigError(f"{name} must be a number, got {raw!r}") from exc
    if not lo <= value <= hi:
        raise ConfigError(f"{name} must be between {lo} and {hi}, got {value}")
    return value


@dataclass(frozen=True)
class Settings:
    openai_api_key: str = field(default="", repr=False)  # never printed in logs/reprs
    embedding_model: str = "text-embedding-3-small"
    chat_model: str = "gpt-4o-mini"
    request_timeout_s: float = 30.0
    chroma_path: Path = Path(".chroma")
    chroma_collection: str = "vectra_kb"
    kb_dir: Path = Path("kb")
    kb_statuses: tuple[str, ...] = ("current",)
    chunk_max_chars: int = 1800
    top_k: int = 4
    min_score: float = 0.30
    max_question_chars: int = 1000
    rate_limit_per_min: int = 30
    log_level: str = "INFO"

    @classmethod
    def from_env(cls, *, require_openai: bool = True) -> Settings:
        load_dotenv()
        key = os.environ.get("OPENAI_API_KEY", "").strip().strip("\"'")
        if require_openai and (not key or key == "sk-replace-me"):
            raise ConfigError("OPENAI_API_KEY is not set. Copy .env.example to .env and fill it.")
        if require_openai and not key.startswith("sk-"):
            raise ConfigError(
                "OPENAI_API_KEY must start with lowercase 'sk-' (check for auto-capitalisation)."
            )
        statuses = tuple(
            s.strip().lower()
            for s in os.environ.get("KB_STATUSES", "current").split(",")
            if s.strip()
        )
        if not statuses:
            raise ConfigError("KB_STATUSES must list at least one status")
        return cls(
            openai_api_key=key,
            embedding_model=os.environ.get("EMBEDDING_MODEL", cls.embedding_model),
            chat_model=os.environ.get("CHAT_MODEL", cls.chat_model),
            request_timeout_s=_float("REQUEST_TIMEOUT_S", cls.request_timeout_s, 1, 300),
            chroma_path=Path(os.environ.get("CHROMA_PATH", ".chroma")),
            chroma_collection=os.environ.get("CHROMA_COLLECTION", cls.chroma_collection),
            kb_dir=Path(os.environ.get("KB_DIR", "kb")),
            kb_statuses=statuses,
            chunk_max_chars=_int("CHUNK_MAX_CHARS", cls.chunk_max_chars, 300, 20000),
            top_k=_int("TOP_K", cls.top_k, 1, 20),
            min_score=_float("MIN_SCORE", cls.min_score, 0.0, 1.0),
            max_question_chars=_int("MAX_QUESTION_CHARS", cls.max_question_chars, 20, 10000),
            rate_limit_per_min=_int("RATE_LIMIT_PER_MIN", cls.rate_limit_per_min, 1, 10000),
            log_level=os.environ.get("LOG_LEVEL", cls.log_level).upper(),
        )
