"""Vectra Logistics IT knowledge-base assistant."""

from __future__ import annotations

from functools import lru_cache
from typing import Any

__version__ = "1.0.0"


@lru_cache(maxsize=1)
def _default_assistant():
    from .factory import build_assistant

    return build_assistant()


def answer(question: str) -> dict[str, Any]:
    """Answer a staff question from the KB.

    Returns ``{"answer": str, "citations": [str], "abstained": bool}``.
    """
    return _default_assistant().answer(question)


__all__ = ["answer", "__version__"]
