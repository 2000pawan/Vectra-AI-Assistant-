"""Mask personal data BEFORE anything is logged or sent to OpenAI.

Regex-based, so it reliably catches emails, phone numbers and employee IDs. Names are only caught
when introduced explicitly ("I'm Anand Sharma", "my name is ..."). A production rollout should
add an NER-based detector (e.g. Microsoft Presidio) on top; see README.
"""

from __future__ import annotations
import html
import re

_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+")
_PHONE_IN = re.compile(r"(?<![\w])(?:\+?91[\s-]?)?[6-9]\d{4}[\s-]?\d{5}(?!\d)")
_PHONE_INTL = re.compile(r"(?<![\w])\+\d{1,3}[\s-]?\d[\d\s-]{7,12}\d(?!\d)")
_EMP_ID = re.compile(r"\bVX\d{5}\b", re.IGNORECASE)
_NAME_INTRO = re.compile(
    r"\b(I['\u2019]m|I am|my name is|this is)\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+){0,2})",
)

_ORDER = (
    ("EMAIL", _EMAIL),
    ("PHONE", _PHONE_INTL),
    ("PHONE", _PHONE_IN),
    ("EMPLOYEE_ID", _EMP_ID),
)


def mask_pii(text: str) -> tuple[str, dict[str, int]]:
    """Return ``(masked_text, counts_by_type)``."""
    counts: dict[str, int] = {}
    text = html.unescape(text) 
    for label, pattern in _ORDER:
        text, n = pattern.subn(f"[{label}]", text)
        if n:
            counts[label] = counts.get(label, 0) + n
    text, n = _NAME_INTRO.subn(lambda m: f"{m.group(1)} [NAME]", text)
    if n:
        counts["NAME"] = n
    return text, counts
