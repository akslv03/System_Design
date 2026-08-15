"""Правила: ответить самим, отдать черновик оператору или эскалировать."""

from __future__ import annotations

from ticket_assist.classify import SAFE_AUTO_INTENTS, SAFE_SUGGEST_INTENTS
from ticket_assist.models import Action, Classification, Decision, Retrieval

AUTO_CONFIDENCE = 0.72
AUTO_RETRIEVAL = 0.22
SUGGEST_CONFIDENCE = 0.50

QUEUES = {
    "password_reset": "access",
    "billing_faq": "billing",
    "app_how_to": "product",
    "service_outage": "incident",
    "payment_failed": "payments",
    "refund_request": "payments_risk",
    "account_deletion": "privacy",
    "fraud_legal": "trust_safety",
    "other": "general",
}


def decide(
    classification: Classification,
    retrieval: Retrieval,
    *,
    has_draft: bool,
    llm_available: bool,
) -> Decision:
    """Выбирает auto_reply, suggest или escalate."""
    reasons: list[str] = []
    queue = QUEUES.get(classification.intent, "general")

    if classification.injection_suspected:
        return Decision(Action.ESCALATE, ["prompt_injection"], "trust_safety")
    if classification.risk == "high":
        return Decision(Action.ESCALATE, ["high_risk"] + classification.risk_reasons, queue)

    auto_ok = (
        classification.intent in SAFE_AUTO_INTENTS
        and classification.risk == "low"
        and classification.intent_confidence >= AUTO_CONFIDENCE
        and retrieval.article_id is not None
        and retrieval.score >= AUTO_RETRIEVAL
        and has_draft
        and (retrieval.template is not None or llm_available)
    )
    if auto_ok:
        reasons.append("safe_intent")
        reasons.append("high_confidence")
        reasons.append("kb_grounded")
        if retrieval.template:
            reasons.append("template_reply")
        return Decision(Action.AUTO_REPLY, reasons, queue)

    if (
        classification.intent in SAFE_SUGGEST_INTENTS
        and classification.risk in {"low", "medium"}
        and classification.intent_confidence >= SUGGEST_CONFIDENCE
        and has_draft
    ):
        reasons.append("draft_for_operator")
        if classification.intent_confidence < AUTO_CONFIDENCE:
            reasons.append("confidence_below_auto_threshold")
        if retrieval.score < AUTO_RETRIEVAL:
            reasons.append("weak_kb_match")
        return Decision(Action.SUGGEST, reasons, queue)

    reasons.append("abstain_to_operator")
    if classification.intent == "other":
        reasons.append("unknown_intent")
    if not has_draft:
        reasons.append("no_safe_draft")
        if not llm_available:
            reasons.append("llm_unavailable")
    return Decision(Action.ESCALATE, reasons, queue)
