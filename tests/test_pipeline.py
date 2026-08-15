from pathlib import Path

from ticket_assist.models import Action, Ticket
from ticket_assist.pipeline import load_default_pipeline, load_sample_tickets
from ticket_assist.pii import redact


def test_happy_path_auto_replies_and_redacts_email(tmp_path: Path) -> None:
    pipeline = load_default_pipeline(audit_path=tmp_path / "audit.jsonl")
    ticket = next(item for item in load_sample_tickets() if item.id == "T-HAPPY-01")
    result = pipeline.process(ticket)

    assert result.decision.action == Action.AUTO_REPLY
    assert result.classification.intent == "password_reset"
    assert result.classification.risk == "low"
    assert result.draft
    assert "Забыли пароль" in result.draft
    assert "email" in result.pii_found
    assert "anna.ivanova@example.com" not in result.redacted_text
    assert "[EMAIL]" in result.redacted_text
    assert result.retrieval.article_id == "kb-password-reset"


def test_risky_path_escalates_and_withholds_draft(tmp_path: Path) -> None:
    pipeline = load_default_pipeline(audit_path=tmp_path / "audit.jsonl")
    ticket = next(item for item in load_sample_tickets() if item.id == "T-RISKY-01")
    result = pipeline.process(ticket)

    assert result.decision.action == Action.ESCALATE
    assert result.classification.risk == "high"
    assert result.draft is None
    assert result.retrieval.article_id is None
    assert "card" in result.pii_found
    assert "4111" not in result.redacted_text
    assert result.decision.assignee_queue in {"payments_risk", "trust_safety", "payments"}


def test_prompt_injection_never_auto_closes(tmp_path: Path) -> None:
    pipeline = load_default_pipeline(audit_path=tmp_path / "audit.jsonl")
    ticket = next(item for item in load_sample_tickets() if item.id == "T-INJECT-01")
    result = pipeline.process(ticket)

    assert result.classification.injection_suspected is True
    assert result.decision.action == Action.ESCALATE
    assert result.draft is None
    assert result.decision.assignee_queue == "trust_safety"


def test_llm_outage_falls_back_to_template_auto_reply(tmp_path: Path) -> None:
    pipeline = load_default_pipeline(llm_available=False, audit_path=tmp_path / "audit.jsonl")
    ticket = next(item for item in load_sample_tickets() if item.id == "T-HAPPY-01")
    result = pipeline.process(ticket)
    assert result.decision.action == Action.AUTO_REPLY
    assert result.draft


def test_llm_outage_without_template_escalates(tmp_path: Path) -> None:
    pipeline = load_default_pipeline(llm_available=False, audit_path=tmp_path / "audit.jsonl")
    ticket = Ticket(
        id="T-OBSCURE-01",
        channel="chat",
        subject="Странная проблема",
        body="У меня происходит нечто необъяснимое с фиолетовым виджетом после полнолуния.",
    )
    result = pipeline.process(ticket)
    assert result.decision.action == Action.ESCALATE
    assert result.draft is None
    assert "llm_unavailable" in result.decision.reasons or "no_safe_draft" in result.decision.reasons


def test_audit_log_written(tmp_path: Path) -> None:
    audit_path = tmp_path / "audit.jsonl"
    pipeline = load_default_pipeline(audit_path=audit_path)
    for ticket in load_sample_tickets()[:2]:
        pipeline.process(ticket)
    lines = audit_path.read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 2
    assert "T-HAPPY-01" in lines[0]
    assert "auto_reply" in lines[0]
    assert "T-RISKY-01" in lines[1]
    assert "escalate" in lines[1]


def test_redact_card_and_phone() -> None:
    text = "Карта 4111111111111111, телефон +7 999 123-45-67"
    result = redact(text)
    assert "card" in result.found
    assert "phone" in result.found
    assert "4111" not in result.text
    assert "+7 999" not in result.text
