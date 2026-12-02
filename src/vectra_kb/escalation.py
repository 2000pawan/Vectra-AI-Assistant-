"""Deterministic safety escalations.

For P1 / security situations the KB requires a phone call, not just an answer (KB-003, KB-006).
These rules fire on the (PII-masked) question and only when the backing article was actually
retrieved, so the added text is always grounded in the KB and always cited.
"""

from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class EscalationRule:
    name: str
    pattern: re.Pattern[str]
    doc_id: str
    message: str


RULES: tuple[EscalationRule, ...] = (
    EscalationRule(
        name="p1_business_stopped",
        pattern=re.compile(
            r"\b(p1|all (the )?(label )?printers|dispatch (is |are )?(blocked|stopped|down)|"
            r"(warehouse|site) (is )?down|nobody can work|many users)\b",
            re.IGNORECASE,
        ),
        doc_id="KB-003",
        message=(
            "This may be a P1 (business-stopping) issue. Raise a P1 ticket AND phone the 24x7 "
            "service desk line on ext. 4357 (KB-003)."
        ),
    ),
    EscalationRule(
        name="security_incident",
        pattern=re.compile(
            r"(ransom|files? (are|were|being) renamed|clicked (on )?(a |the )?(suspicious|phishing)|"
            r"entered my password|phishing)",
            re.IGNORECASE,
        ),
        doc_id="KB-006",
        message=(
            "Security incident: disconnect from the network (do not shut the laptop down) and "
            "call SecOps immediately on ext. 7333 (KB-006)."
        ),
    ),
)


def triggered(question: str, available_doc_ids: set[str]) -> list[EscalationRule]:
    return [r for r in RULES if r.doc_id in available_doc_ids and r.pattern.search(question)]
