"""Поиск статьи в базе знаний по тексту обращения."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from ticket_assist.models import Retrieval


class KnowledgeRetriever:
    """Ищет ближайшую статью базы знаний через TF-IDF."""
    def __init__(self, articles: Sequence[dict[str, Any]]) -> None:
        if not articles:
            raise ValueError("база знаний пустая")
        self._articles = list(articles)
        corpus = [
            f"{item.get('title', '')} {item.get('intent', '')} {item.get('body', '')}"
            for item in self._articles
        ]
        self._vectorizer = TfidfVectorizer(ngram_range=(1, 2), min_df=1)
        self._matrix = self._vectorizer.fit_transform(corpus)

    def search(self, text: str, intent: str | None = None) -> Retrieval:
        """Возвращает статью той же темы, если она достаточно похожа."""
        query = self._vectorizer.transform([text])
        scores = cosine_similarity(query, self._matrix)[0]
        ranked = sorted(enumerate(scores), key=lambda item: item[1], reverse=True)

        chosen_idx, chosen_score = ranked[0]
        if intent:
            match = next(
                (
                    (idx, score)
                    for idx, score in ranked
                    if self._articles[idx].get("intent") == intent
                ),
                None,
            )
            if match is None:
                return Retrieval(article_id=None, title=None, score=float(ranked[0][1]))
            chosen_idx, chosen_score = match

        article = self._articles[chosen_idx]
        if chosen_score < 0.08:
            return Retrieval(article_id=None, title=None, score=float(chosen_score))
        return Retrieval(
            article_id=str(article["id"]),
            title=str(article.get("title")),
            score=float(chosen_score),
            snippet=str(article.get("body", ""))[:280],
            template=article.get("template"),
        )
