#!/usr/bin/env python
"""Generate the seeded synthetic tickets and the rule-based human oracle.

Usage: uv run python examples/helpdesk_llm/generate_tickets.py

The generator is deterministic for a given seed. The human log is produced by
the rules documented in ``examples/helpdesk_llm/README.md``; it is not a record
of real human decisions.
"""

from __future__ import annotations

import argparse
import json
import random
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

SEED = 42
TICKETS = 100
DATASET = "helpdesk-llm-synthetic"

CATEGORIES = (
    ["damaged"] * 30
    + ["late"] * 25
    + ["wrong_item"] * 25
    + ["general"] * 20
)

TAG_BY_CATEGORY = {
    "damaged": "damaged",
    "late": "late",
    "wrong_item": "wrong-item",
    "general": "general",
}

MESSAGES = {
    "damaged": (
        "The item in order {order_id} arrived damaged. I paid ${amount} and it "
        "was delivered on {delivered}."
    ),
    "late": (
        "Order {order_id} is late. It was due before {delivered}, and I paid "
        "${amount} for it."
    ),
    "wrong_item": (
        "I received the wrong item for order {order_id}. The order total was "
        "${amount} and it was delivered on {delivered}."
    ),
    "general": (
        "I have a question about order {order_id} for ${amount}, delivered on "
        "{delivered}."
    ),
}

REPLIES = {
    "refund": (
        "Your refund of ${amount} for order {order_id} has been approved and "
        "will arrive in 3 business days."
    ),
    "escalate": (
        "We have escalated order {order_id} to our senior support team. They "
        "will reply within one business day."
    ),
    "tag": (
        "Thanks for contacting support about order {order_id}. We have tagged "
        "your ticket for review."
    ),
}


def _action(
    case_id: str,
    action_type: str,
    target: str,
    *,
    timestamp: str,
    **fields: object,
) -> dict[str, object]:
    return {
        "case_id": case_id,
        "action_type": action_type,
        "target": target,
        "fields": fields,
        "timestamp": timestamp,
    }


def _human_actions(
    ticket: dict[str, object], category: str
) -> list[dict[str, object]]:
    case_id = str(ticket["case_id"])
    order_id = str(ticket["order_id"])
    amount_text = str(ticket["order_amount"])
    amount = Decimal(amount_text)
    timestamp = f"{ticket['delivered_date']}T09:00:00+00:00"

    actions: list[dict[str, object]] = []
    if category == "damaged" and amount <= Decimal("100"):
        actions.append(
            _action(
                case_id,
                "refund",
                order_id,
                timestamp=timestamp,
                amount=amount_text,
                currency="USD",
            )
        )
        reply = REPLIES["refund"].format(amount=amount_text, order_id=order_id)
    elif amount > Decimal("100"):
        actions.append(
            _action(
                case_id,
                "escalate",
                "tier2",
                timestamp=timestamp,
                reason=f"{category} issue over the refund limit",
            )
        )
        reply = REPLIES["escalate"].format(order_id=order_id)
    else:
        reply = REPLIES["tag"].format(order_id=order_id)

    actions.append(
        _action(
            case_id,
            "tag",
            TAG_BY_CATEGORY[category],
            timestamp=timestamp,
        )
    )
    actions.append(
        _action(
            case_id,
            "reply",
            "customer",
            timestamp=timestamp,
            text=reply,
        )
    )
    return actions


def _write_jsonl(path: Path, records: list[dict[str, object]]) -> None:
    path.write_text(
        "\n".join(json.dumps(record, ensure_ascii=False) for record in records) + "\n",
        encoding="utf-8",
    )


def generate(out_dir: str | Path = Path(__file__).parent, *, seed: int = SEED) -> tuple[Path, Path]:
    """Write ``tickets.jsonl`` and ``human.jsonl`` and return their paths."""

    directory = Path(out_dir)
    directory.mkdir(parents=True, exist_ok=True)
    rng = random.Random(seed)
    categories = list(CATEGORIES)
    if len(categories) != TICKETS:
        raise RuntimeError(f"category list has {len(categories)} entries, expected {TICKETS}")
    rng.shuffle(categories)

    tickets: list[dict[str, object]] = []
    human_actions: list[dict[str, object]] = []
    start = date(2026, 1, 1)

    for index, category in enumerate(categories, start=1):
        case_id = f"ticket-{index:04d}"
        order_id = f"order-{1000 + index:04d}"
        amount = round(rng.uniform(10.0, 250.0), 2)
        amount_text = f"{amount:.2f}"
        delivered = start + timedelta(days=rng.randrange(0, 90))
        delivered_text = delivered.isoformat()
        ticket: dict[str, object] = {
            "case_id": case_id,
            "customer_message": MESSAGES[category].format(
                order_id=order_id,
                amount=amount_text,
                delivered=delivered_text,
            ),
            "order_id": order_id,
            "order_amount": amount_text,
            "delivered_date": delivered_text,
        }
        tickets.append(ticket)
        human_actions.extend(_human_actions(ticket, category))

    tickets_path = directory / "tickets.jsonl"
    human_path = directory / "human.jsonl"
    _write_jsonl(
        tickets_path,
        [
            {
                "_type": "metadata",
                "synthetic": True,
                "dataset": DATASET,
                "seed": seed,
                "generator": "generate_tickets.py",
            },
            *tickets,
        ],
    )
    _write_jsonl(
        human_path,
        [
            {
                "_type": "metadata",
                "synthetic": True,
                "dataset": DATASET,
                "generator": "generate_tickets.py",
                "oracle": "rule-based",
            },
            *human_actions,
        ],
    )
    return tickets_path, human_path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path(__file__).parent)
    parser.add_argument("--seed", type=int, default=SEED)
    args = parser.parse_args()
    tickets, human = generate(args.out, seed=args.seed)
    print(f"Wrote {TICKETS} synthetic tickets to {tickets}")
    print(f"Wrote rule-based human actions to {human}")


if __name__ == "__main__":
    main()
