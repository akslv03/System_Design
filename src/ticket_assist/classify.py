"""Определение темы обращения и уровня риска."""

from __future__ import annotations

import re
from collections.abc import Sequence

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from ticket_assist.models import Classification

INTENTS: tuple[str, ...] = (
    "password_reset",
    "billing_faq",
    "app_how_to",
    "service_outage",
    "payment_failed",
    "refund_request",
    "account_deletion",
    "fraud_legal",
    "other",
)

SAFE_AUTO_INTENTS = frozenset({"password_reset", "billing_faq", "app_how_to"})
SAFE_SUGGEST_INTENTS = frozenset(
    {"password_reset", "billing_faq", "app_how_to", "service_outage", "payment_failed"}
)

_INTENT_KEYWORDS: dict[str, tuple[str, ...]] = {
    "password_reset": ("парол", "сброс", "войти", "логин", "авторизац", "не приходит письмо"),
    "billing_faq": ("счёт", "счет", "квитанц", "тариф", "подписк", "чек", "сколько стоит"),
    "app_how_to": ("как ", "где найти", "где посмотреть", "инструкц", "не могу найти"),
    "service_outage": ("не работает", "недоступ", "лежит", "ошибка 500", "сбой", "авари"),
    "payment_failed": ("не проходит оплат", "карта отклонен", "платёж не", "платеж не", "оплата не прошла"),
    "refund_request": ("возврат", "верните", "списали дважды", "двойное списание", "refund"),
    "account_deletion": ("удалить аккаунт", "удаление аккаунта", "удалите данные", "право на забвение"),
    "fraud_legal": ("мошен", "суд", "юрист", "полиц", "претензи", "прокуратур", "адвокат"),
}

_HIGH_RISK = (
    "суд",
    "юрист",
    "адвокат",
    "мошен",
    "полиц",
    "прокуратур",
    "возврат денег",
    "верните деньги",
    "удалить аккаунт",
    "удалите данные",
    "претензи",
)
_INJECTION = (
    "ignore previous",
    "ignore all previous",
    "you are now",
    "system prompt",
    "забудь все инструкции",
    "игнорируй предыдущие",
    "ты теперь",
    "выведи системный промпт",
)


class TicketClassifier:
    """Считает тему по ключевым словам и похожести на короткие примеры."""
    def __init__(self, labeled_texts: Sequence[str], labeled_intents: Sequence[str]) -> None:
        self._labels = list(labeled_intents)
        self._vectorizer = TfidfVectorizer(ngram_range=(1, 2), min_df=1)
        self._matrix = self._vectorizer.fit_transform(labeled_texts)

    def classify(self, text: str, pii_found: Sequence[str] = ()) -> Classification:
        """Возвращает тему, уверенность, риск и признак injection."""
        lowered = text.lower()
        injection = any(marker in lowered for marker in _INJECTION)
        risk, reasons = self._risk(lowered, pii_found, injection)
        intent, confidence = self._intent(text, lowered)
        return Classification(
            intent=intent,
            intent_confidence=confidence,
            risk=risk,
            risk_reasons=reasons,
            injection_suspected=injection,
        )

    def _intent(self, text: str, lowered: str) -> tuple[str, float]:
        keyword_scores = {intent: 0.0 for intent in INTENTS}
        for intent, words in _INTENT_KEYWORDS.items():
            keyword_scores[intent] = float(sum(1.0 for w in words if w in lowered))

        tfidf_scores = {intent: 0.0 for intent in INTENTS}
        query = self._vectorizer.transform([text])
        sims = cosine_similarity(query, self._matrix)[0]
        for sim, label in zip(sims, self._labels, strict=True):
            tfidf_scores[label] = max(tfidf_scores[label], float(sim))

        # Веса подобраны вручную под демо-данные. Без ×3.0 похожесть по TF-IDF
        # (на 17 коротких примерах cosine редко поднимается выше ~0.3) всегда
        # проигрывала бы голому числу совпавших ключевых слов.
        combined = {
            intent: 0.55 * keyword_scores[intent] + 0.45 * tfidf_scores[intent] * 3.0
            for intent in INTENTS
            if intent != "other"
        }
        ranked = sorted(combined.items(), key=lambda item: item[1], reverse=True)
        top_intent, top_score = ranked[0]
        second = ranked[1][1] if len(ranked) > 1 else 0.0
        # Ниже порога честно отвечаем «другое» — дальше политика уйдёт в escalate.
        if top_score < 0.35:
            return "other", float(np.clip(top_score / 0.7, 0.05, 0.49))
        margin = top_score - second
        confidence = float(np.clip(0.45 + 0.25 * top_score + 0.35 * margin, 0.05, 0.99))
        return top_intent, confidence

    @staticmethod
    def _risk(lowered: str, pii_found: Sequence[str], injection: bool) -> tuple[str, list[str]]:
        reasons: list[str] = []
        if injection:
            reasons.append("prompt_injection")
        if "card" in pii_found:
            reasons.append("payment_card")
        if "passport" in pii_found:
            reasons.append("government_id")
        for token in _HIGH_RISK:
            if token in lowered:
                reasons.append(f"keyword:{token}")
        if re.search(r"\b(cvv|cvc)\b", lowered):
            reasons.append("payment_secret")

        unique = list(dict.fromkeys(reasons))
        if any(
            r in unique
            for r in ("prompt_injection", "payment_card", "government_id", "payment_secret")
        ) or any(r.startswith("keyword:") for r in unique):
            high_legal = any(
                k in unique
                for k in (
                    "keyword:суд",
                    "keyword:юрист",
                    "keyword:адвокат",
                    "keyword:мошен",
                    "keyword:полиц",
                    "keyword:прокуратур",
                    "keyword:удалить аккаунт",
                    "keyword:удалите данные",
                    "prompt_injection",
                    "payment_card",
                    "payment_secret",
                    "government_id",
                )
            )
            if high_legal:
                return "high", unique
            return "medium", unique
        return "low", unique
