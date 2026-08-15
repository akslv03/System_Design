"""Структуры данных: тикет, классификация, решение, результат пайплайна."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class Action(str, Enum):
    AUTO_REPLY = "auto_reply"
    SUGGEST = "suggest"
    ESCALATE = "escalate"


@dataclass(frozen=True)
class Ticket:
    id: str
    channel: str
    subject: str
    body: str
    user_id: str = "anonymous"


@dataclass
class Redaction:
    text: str
    found: list[str] = field(default_factory=list)


@dataclass
class Classification:
    intent: str
    intent_confidence: float
    risk: str
    risk_reasons: list[str] = field(default_factory=list)
    injection_suspected: bool = False


@dataclass
class Retrieval:
    article_id: str | None
    title: str | None
    score: float
    snippet: str | None = None
    template: str | None = None


@dataclass
class Decision:
    action: Action
    reasons: list[str]
    assignee_queue: str


@dataclass
class PipelineResult:
    ticket_id: str
    redacted_text: str
    pii_found: list[str]
    classification: Classification
    retrieval: Retrieval
    decision: Decision
    draft: str | None
    hot_path_ms: float

    def to_audit_record(self) -> dict[str, Any]:
        return {
            "ticket_id": self.ticket_id,
            "action": self.decision.action.value,
            "intent": self.classification.intent,
            "intent_confidence": round(self.classification.intent_confidence, 4),
            "risk": self.classification.risk,
            "risk_reasons": self.classification.risk_reasons,
            "injection_suspected": self.classification.injection_suspected,
            "pii_found": self.pii_found,
            "kb_article_id": self.retrieval.article_id,
            "kb_score": round(self.retrieval.score, 4),
            "assignee_queue": self.decision.assignee_queue,
            "decision_reasons": self.decision.reasons,
            "draft_emitted": bool(self.draft),
            "hot_path_ms": round(self.hot_path_ms, 2),
        }
