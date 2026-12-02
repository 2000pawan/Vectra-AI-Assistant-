"""Thin OpenAI wrappers behind small interfaces so tests can inject fakes."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol


class Embedder(Protocol):
    def embed(self, texts: Sequence[str]) -> list[list[float]]: ...


class ChatModel(Protocol):
    def complete_json(self, system: str, user: str) -> str: ...


class OpenAIEmbedder:
    def __init__(self, api_key: str, model: str, timeout: float, batch_size: int = 64) -> None:
        from openai import OpenAI

        self._client = OpenAI(api_key=api_key, timeout=timeout, max_retries=3)
        self._model = model
        self._batch = batch_size

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        out: list[list[float]] = []
        for i in range(0, len(texts), self._batch):
            batch = list(texts[i : i + self._batch])
            resp = self._client.embeddings.create(model=self._model, input=batch)
            out.extend(d.embedding for d in sorted(resp.data, key=lambda d: d.index))
        return out


class OpenAIChat:
    def __init__(self, api_key: str, model: str, timeout: float) -> None:
        from openai import OpenAI

        self._client = OpenAI(api_key=api_key, timeout=timeout, max_retries=3)
        self._model = model

    def complete_json(self, system: str, user: str) -> str:
        resp = self._client.chat.completions.create(
            model=self._model,
            temperature=0,
            max_tokens=600,
            response_format={"type": "json_object"},
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
        )
        return resp.choices[0].message.content or ""
