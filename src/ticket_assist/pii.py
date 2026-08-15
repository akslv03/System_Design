"""Маскирование персональных данных в тексте обращения."""

from __future__ import annotations

import re

from ticket_assist.models import Redaction

EMAIL = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
PHONE = re.compile(r"(?:\+7|8)[\s\-]?(?:\(?\d{3}\)?[\s\-]?)?\d{3}[\s\-]?\d{2}[\s\-]?\d{2}")
CARD = re.compile(r"\b(?:\d[ \-]*){13,19}\b")
PASSPORT = re.compile(r"\b\d{4}\s?\d{6}\b")

_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("card", CARD),
    ("email", EMAIL),
    ("phone", PHONE),
    ("passport", PASSPORT),
]


def redact(text: str) -> Redaction:
    """Заменяет email, телефон, карту и паспорт на метки вроде [EMAIL]."""
    found: list[str] = []
    redacted = text
    for label, pattern in _PATTERNS:
        if pattern.search(redacted):
            found.append(label)
            redacted = pattern.sub(f"[{label.upper()}]", redacted)
    return Redaction(text=redacted, found=sorted(set(found)))
