"""The answer pipeline: mask PII -> retrieve -> threshold -> LLM -> validate -> escalate."""

from __future__ import annotations

import json
import logging
import re
import uuid
from typing import Any

from .config import Settings
from .escalation import triggered
from .llm import ChatModel, Embedder
from .models import Retrieved
from .pii import mask_pii
from .prompts import SYSTEM_PROMPT, build_user_prompt
from .store import VectorStore

log = logging.getLogger("vectra_kb")

ABSTAIN_MESSAGE = (
    "I couldn't find this in the IT knowledge base, so I can't give a reliable answer. "
    "Please raise a ticket with the IT service desk and an agent will help you."
)
UNAVAILABLE_MESSAGE = (
    "The assistant is temporarily unavailable. Please raise a ticket with the IT service desk."
)
EMPTY_MESSAGE = "Please type your IT question and I will look it up in the knowledge base."

_SENTENCE = re.compile(r"[.!?\n]+")
_DISABLE_SECURITY = re.compile(
    r"\b(disable|turn off|switch off|uninstall|stop)\b.*\b(antivirus|anti-virus|defender|"
    r"endpoint protection)\b",
    re.IGNORECASE,
)
_NEGATION = re.compile(r"\b(never|not|don't|do not|must not)\b", re.IGNORECASE)


def _unsafe(answer: str) -> bool:
    """Output guard: block advice to disable security software (forbidden by KB-006)."""
    for sentence in _SENTENCE.split(answer):
        if _DISABLE_SECURITY.search(sentence) and not _NEGATION.search(sentence):
            return True
    return False


def _escape(text: str) -> str:
    return text.replace("</kb_doc", "<\\/kb_doc")


def _block(r: Retrieved) -> str:
    c = r.chunk
    return (
        f'<kb_doc id="{c.doc_id}" title="{_escape(c.title)}" section="{_escape(c.section)}" '
        f'effective_date="{c.effective_date}">\n{_escape(c.content)}\n</kb_doc>'
    )


class Assistant:
    def __init__(
        self, settings: Settings, embedder: Embedder, store: VectorStore, chat: ChatModel
    ) -> None:
        self._s = settings
        self._embedder = embedder
        self._store = store
        self._chat = chat

    # ------------------------------------------------------------------ public API
    def answer(self, question: str) -> dict[str, Any]:
        return self.answer_with_trace(question)[0]

    def answer_with_trace(self, question: str) -> tuple[dict[str, Any], dict[str, Any]]:
        """Like ``answer`` but also returns a debug trace (used by the eval harness)."""
        rid = uuid.uuid4().hex[:8]
        trace: dict[str, Any] = {"request_id": rid, "retrieved_docs": [], "top_score": 0.0}
        try:
            result = self._run(question, trace)
        except Exception:  # noqa: BLE001 - never leak stack traces or crash the service desk UI
            log.exception("request_id=%s pipeline failure", rid)
            trace["reason"] = "error"
            result = self._abstain(UNAVAILABLE_MESSAGE)
        log.info(
            "request_id=%s abstained=%s reason=%s top_score=%.3f docs=%s pii=%s q=%r",
            rid,
            result["abstained"],
            trace.get("reason"),
            trace["top_score"],
            trace["retrieved_docs"],
            trace.get("pii", {}),
            trace.get("masked_question", ""),
        )
        return result, trace

    # ------------------------------------------------------------------ internals
    @staticmethod
    def _abstain(message: str = ABSTAIN_MESSAGE) -> dict[str, Any]:
        return {"answer": message, "citations": [], "abstained": True}

    def _run(self, question: str, trace: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(question, str) or not question.strip():
            trace["reason"] = "empty_question"
            return self._abstain(EMPTY_MESSAGE)

        masked, pii_counts = mask_pii(question.strip()[: self._s.max_question_chars])
        trace["masked_question"], trace["pii"] = masked, pii_counts

        embedding = self._embedder.embed([masked])[0]
        hits = self._store.search(embedding, self._s.top_k, self._s.kb_statuses)
        trace["retrieved_docs"] = list(dict.fromkeys(h.chunk.doc_id for h in hits))
        trace["top_score"] = hits[0].score if hits else 0.0
        available = set(trace["retrieved_docs"])
        rules = triggered(masked, available)

        if not hits or trace["top_score"] < self._s.min_score:
            trace["reason"] = "below_threshold"
            return self._apply_escalation(self._abstain(), rules)

        raw = self._chat.complete_json(
            SYSTEM_PROMPT, build_user_prompt(masked, [_block(h) for h in hits])
        )
        result = self._validate(raw, available, trace)
        return self._apply_escalation(result, rules)

    def _validate(self, raw: str, available: set[str], trace: dict[str, Any]) -> dict[str, Any]:
        try:
            data = json.loads(raw)
            answer, cites, abstained = data["answer"], data["citations"], data["abstained"]
            if not isinstance(answer, str) or not isinstance(abstained, bool):
                raise TypeError
            if not isinstance(cites, list):
                raise TypeError
        except (ValueError, KeyError, TypeError):
            trace["reason"] = "bad_model_output"
            return self._abstain()

        if abstained:
            trace["reason"] = "model_abstained"
            return self._abstain()

        # Only keep citations that really were in the retrieved context (no invented sources).
        valid = [c for c in dict.fromkeys(cites) if isinstance(c, str) and c in available]
        if not valid:
            trace["reason"] = "no_valid_citation"
            return self._abstain()
        if _unsafe(answer):
            trace["reason"] = "output_guard"
            return self._abstain()

        answer, _ = mask_pii(answer)  # safety net: never echo personal data
        trace["reason"] = "answered"
        return {"answer": answer.strip(), "citations": valid, "abstained": False}

    @staticmethod
    def _apply_escalation(result: dict[str, Any], rules) -> dict[str, Any]:
        if not rules:
            return result
        footer = "\n\n".join(r.message for r in rules)
        cites = list(result["citations"])
        for r in rules:
            if r.doc_id not in cites:
                cites.append(r.doc_id)
        if result["abstained"]:
            return {"answer": footer, "citations": cites, "abstained": False}
        return {"answer": f"{result['answer']}\n\n{footer}", "citations": cites, "abstained": False}
