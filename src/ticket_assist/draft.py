"""Сборка черновика ответа: сначала шаблон из базы, иначе запасной текст."""

from __future__ import annotations

from ticket_assist.models import Classification, Retrieval

GENERIC_HANDOFF = (
    "Мы получили обращение и передали его оператору. "
    "Ответим в рамках SLA. Не отвечайте на это письмо, если вопрос уже решён."
)


def build_draft(
    *,
    classification: Classification,
    retrieval: Retrieval,
    llm_available: bool,
) -> str | None:
    """Собирает текст ответа или None, если писать пользователю нельзя."""
    if classification.risk == "high" or classification.injection_suspected:
        return None
    if retrieval.template:
        return retrieval.template
    if not llm_available:
        return None
    if retrieval.snippet:
        return (
            "Здравствуйте! Похоже, ваш вопрос близок к статье "
            f"«{retrieval.title}». Кратко: {retrieval.snippet} "
            "Если это не помогло, напишите, пожалуйста, подробнее — оператор подключится."
        )
    return GENERIC_HANDOFF
