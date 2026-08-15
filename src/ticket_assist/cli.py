"""Запуск демо в терминале."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from ticket_assist.models import PipelineResult
from ticket_assist.pipeline import load_default_pipeline, load_sample_tickets


def _print_result(result: PipelineResult) -> None:
    cls_ = result.classification
    print(f"\n=== {result.ticket_id} ===")
    print(f"intent:     {cls_.intent}  (confidence={cls_.intent_confidence:.2f})")
    print(f"risk:       {cls_.risk}  reasons={cls_.risk_reasons or '-'}")
    print(f"injection:  {cls_.injection_suspected}")
    print(f"pii:        {result.pii_found or '-'}")
    print(
        f"kb:         {result.retrieval.article_id or 'none'}  "
        f"(score={result.retrieval.score:.2f})"
    )
    print(f"action:     {result.decision.action.value}")
    print(f"queue:      {result.decision.assignee_queue}")
    print(f"why:        {', '.join(result.decision.reasons)}")
    print(f"hot_path:   {result.hot_path_ms:.1f} ms")
    if result.draft:
        print(f"draft:\n{result.draft}")
    else:
        print("draft:      скрыт, отвечает оператор")


def main() -> None:
    """Обрабатывает демо-тикеты и печатает отчёт."""
    parser = argparse.ArgumentParser(description="Демо обработки тикетов поддержки")
    parser.add_argument(
        "--llm-down",
        action="store_true",
        help="Считать, что генерация недоступна: только шаблоны, иначе эскалация",
    )
    parser.add_argument(
        "--audit",
        type=Path,
        default=None,
        help="Путь к журналу (по умолчанию outputs/audit.jsonl)",
    )
    args = parser.parse_args()

    pipeline = load_default_pipeline(llm_available=not args.llm_down, audit_path=args.audit)
    tickets = load_sample_tickets()
    results = [pipeline.process(ticket) for ticket in tickets]
    for result in results:
        _print_result(result)

    print("\n--- журнал ---")
    print(f"записано {len(results)} записей в {pipeline.audit.path}")
    last = json.loads(pipeline.audit.path.read_text(encoding="utf-8").strip().splitlines()[-1])
    print(f"последнее действие: {last['ticket_id']} -> {last['action']}")


if __name__ == "__main__":
    main()
