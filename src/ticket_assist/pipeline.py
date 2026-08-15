"""Сборка конвейера и обработка одного тикета."""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from ticket_assist.audit import AuditLog
from ticket_assist.classify import TicketClassifier
from ticket_assist.draft import build_draft
from ticket_assist.models import PipelineResult, Ticket
from ticket_assist.pii import redact
from ticket_assist.policy import decide
from ticket_assist.retrieve import KnowledgeRetriever

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data"


def _load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


class TicketAssistPipeline:
    """Последовательность: маскирование → тема/риск → поиск → черновик → решение."""
    def __init__(
        self,
        classifier: TicketClassifier,
        retriever: KnowledgeRetriever,
        audit: AuditLog,
        *,
        llm_available: bool = True,
    ) -> None:
        self.classifier = classifier
        self.retriever = retriever
        self.audit = audit
        self.llm_available = llm_available

    def process(self, ticket: Ticket) -> PipelineResult:
        """Прогоняет тикет через все шаги и пишет строку в журнал."""
        started = time.perf_counter()
        combined = f"{ticket.subject}\n{ticket.body}"
        redaction = redact(combined)
        classification = self.classifier.classify(redaction.text, redaction.found)
        hot_path_ms = (time.perf_counter() - started) * 1000

        retrieval = self.retriever.search(redaction.text, intent=classification.intent)
        draft = build_draft(
            classification=classification,
            retrieval=retrieval,
            llm_available=self.llm_available,
        )
        decision = decide(
            classification,
            retrieval,
            has_draft=bool(draft),
            llm_available=self.llm_available,
        )
        if decision.action.value == "escalate":
            draft = None

        result = PipelineResult(
            ticket_id=ticket.id,
            redacted_text=redaction.text,
            pii_found=redaction.found,
            classification=classification,
            retrieval=retrieval,
            decision=decision,
            draft=draft,
            hot_path_ms=hot_path_ms,
        )
        self.audit.write(result.to_audit_record())
        return result


def load_default_pipeline(
    *,
    llm_available: bool = True,
    audit_path: Path | None = None,
) -> TicketAssistPipeline:
    """Собирает классификатор, поиск и журнал из файлов в data/."""
    examples = _load_json(DATA / "intent_examples.json")
    articles = _load_json(DATA / "knowledge_base.json")
    classifier = TicketClassifier(
        [row["text"] for row in examples],
        [row["intent"] for row in examples],
    )
    retriever = KnowledgeRetriever(articles)
    audit = AuditLog(audit_path or (ROOT / "outputs" / "audit.jsonl"))
    return TicketAssistPipeline(
        classifier,
        retriever,
        audit,
        llm_available=llm_available,
    )


def load_sample_tickets() -> list[Ticket]:
    """Читает демо-тикеты из data/sample_tickets.json."""
    raw = _load_json(DATA / "sample_tickets.json")
    return [Ticket(**item) for item in raw]
