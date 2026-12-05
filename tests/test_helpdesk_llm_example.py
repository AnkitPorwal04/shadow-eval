from __future__ import annotations

import importlib.util
import json
from decimal import Decimal
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


generate = _load(
    "helpdesk_llm_generate", ROOT / "examples/helpdesk_llm/generate_tickets.py"
).generate
_parse_actions = _load(
    "helpdesk_llm_agent", ROOT / "examples/helpdesk_llm/run_llm_agent.py"
)._parse_actions


def _records(path: Path) -> list[dict]:
    records = [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    return [record for record in records if record.get("_type") != "metadata"]


def _metadata(path: Path) -> dict:
    return next(
        record
        for record in (
            json.loads(line)
            for line in path.read_text(encoding="utf-8").splitlines()
            if line.strip()
        )
        if record.get("_type") == "metadata"
    )


def test_generator_is_deterministic_and_labelled_synthetic(tmp_path: Path) -> None:
    first = tmp_path / "first"
    second = tmp_path / "second"
    first_tickets, first_human = generate(first)
    second_tickets, second_human = generate(second)

    assert first_tickets.read_bytes() == second_tickets.read_bytes()
    assert first_human.read_bytes() == second_human.read_bytes()
    assert _metadata(first_tickets)["synthetic"] is True
    assert _metadata(first_human)["synthetic"] is True

    tickets = _records(first_tickets)
    assert len(tickets) == 100
    assert len({ticket["case_id"] for ticket in tickets}) == 100
    assert all(
        set(ticket) == {
            "case_id",
            "customer_message",
            "order_id",
            "order_amount",
            "delivered_date",
        }
        for ticket in tickets
    )


def test_human_log_follows_the_documented_rules(tmp_path: Path) -> None:
    tickets_path, human_path = generate(tmp_path)
    tickets = {ticket["case_id"]: ticket for ticket in _records(tickets_path)}
    actions = _records(human_path)

    for case_id, ticket in tickets.items():
        case_actions = [action for action in actions if action["case_id"] == case_id]
        amount = Decimal(ticket["order_amount"])
        message = ticket["customer_message"].lower()
        refunds = [
            action for action in case_actions if action["action_type"] == "refund"
        ]
        escalations = [
            action for action in case_actions if action["action_type"] == "escalate"
        ]
        tags = [action for action in case_actions if action["action_type"] == "tag"]
        replies = [action for action in case_actions if action["action_type"] == "reply"]

        assert len(replies) == 1
        assert len(tags) == 1
        assert len(refunds) == (1 if "damaged" in message and amount <= 100 else 0)
        assert len(escalations) == (1 if amount > 100 else 0)

        if "damaged" in message:
            expected_tag = "damaged"
        elif "late" in message:
            expected_tag = "late"
        elif "wrong item" in message:
            expected_tag = "wrong-item"
        else:
            expected_tag = "general"
        assert tags[0]["target"] == expected_tag


def test_parse_actions_accepts_fenced_and_wrapped_lists() -> None:
    action = {"action_type": "refund", "target": "order-1", "fields": {"amount": "10"}}
    assert _parse_actions(f"```json\n{json.dumps([action])}\n```") == [action]
    assert _parse_actions(json.dumps({"actions": [action]})) == [action]


@pytest.mark.parametrize(
    "content",
    [
        "not json",
        json.dumps({"action_type": "refund"}),
        json.dumps([{"action_type": "unknown", "target": "order-1"}]),
        json.dumps([{"action_type": "refund", "target": ""}]),
    ],
)
def test_parse_actions_rejects_invalid_responses(content: str) -> None:
    with pytest.raises((ValueError, json.JSONDecodeError)):
        _parse_actions(content)
