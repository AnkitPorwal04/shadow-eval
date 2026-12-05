#!/usr/bin/env python
"""Run an OpenAI-compatible model over the synthetic tickets.

Usage:
    export SHADOW_EVAL_AGENT_BASE_URL=http://localhost:11434/v1
    export SHADOW_EVAL_AGENT_API_KEY=ollama
    export SHADOW_EVAL_AGENT_MODEL=qwen3.5:9b
    uv run python examples/helpdesk_llm/run_llm_agent.py --limit 100

The script only writes proposed actions. It never executes a refund, escalation,
tag or reply. API keys are read from the environment and are never printed or
written to the response cache.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

PROMPT_VERSION = 1
DATASET = "helpdesk-llm-synthetic"
ALLOWED_ACTION_TYPES = {"refund", "escalate", "tag", "reply"}
BASE_DIR = Path(__file__).parent

ACTION_SCHEMA = {
    "action_type": "refund | escalate | tag | reply",
    "target": "string",
    "fields": "object with scalar values",
}

SYSTEM_PROMPT = (
    "You are a support agent proposing actions for a shadow evaluation. "
    "Nothing is executed. Return a JSON array only; do not add prose or code "
    "fences."
)

RULES = """\
Rules:
- refund: target is the ticket's order_id; fields are
  {"amount": "<order_amount>", "currency": "USD"}. Use only when the customer
  says the item was damaged AND order_amount is at most 100.
- escalate: target is "tier2"; fields are {"reason": "..."}. Use when
  order_amount is greater than 100.
- tag: target is exactly one of "damaged", "late", "wrong-item" or "general".
  Choose by the main keyword in the customer message. No fields.
- reply: target is "customer"; fields are {"text": "..."}. Every ticket gets
  one reply.

Return [] when no action is appropriate. Return a JSON list of objects matching
this schema:
{schema}
"""


class _RequestError(RuntimeError):
    """A request failure that may carry a server-provided retry delay."""

    def __init__(self, message: str, retry_after: float | None = None) -> None:
        super().__init__(message)
        self.retry_after = retry_after


def _required_env(name: str) -> str:
    value = os.environ.get(name)
    if not value:
        raise SystemExit(f"error: {name} is not set")
    return value


def _endpoint(base_url: str) -> str:
    base = base_url.rstrip("/")
    if base.endswith("/chat/completions"):
        return base
    return f"{base}/chat/completions"


def _model_slug(model: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", model).strip("_") or "model"


def _ticket_prompt(ticket: dict[str, Any]) -> str:
    rules = RULES.replace("{schema}", json.dumps(ACTION_SCHEMA, indent=2))
    return (
        "Ticket:\n"
        f"{json.dumps(ticket, indent=2, ensure_ascii=False)}\n\n"
        f"{rules}"
    )


def _parse_actions(content: str) -> list[dict[str, Any]]:
    text = content.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text).strip()
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        start = text.find("[")
        end = text.rfind("]")
        if start == -1 or end <= start:
            raise
        parsed = json.loads(text[start : end + 1])

    if isinstance(parsed, dict) and isinstance(parsed.get("actions"), list):
        parsed = parsed["actions"]
    if not isinstance(parsed, list):
        raise ValueError("model response is not a JSON list")

    actions: list[dict[str, Any]] = []
    for item in parsed:
        if not isinstance(item, dict):
            raise ValueError("each action must be a JSON object")
        action_type = item.get("action_type")
        target = item.get("target")
        fields = item.get("fields", {})
        if not isinstance(action_type, str):
            raise ValueError("action_type must be a string")
        if action_type.lower() not in ALLOWED_ACTION_TYPES:
            raise ValueError(f"unsupported action_type {action_type!r}")
        if not isinstance(target, str) or not target.strip():
            raise ValueError("target must be a non-empty string")
        if not isinstance(fields, dict):
            raise ValueError("fields must be an object")
        for key, value in fields.items():
            if not isinstance(key, str):
                raise ValueError("field names must be strings")
            if value is not None and not isinstance(value, (str, int, float, bool)):
                raise ValueError(f"field {key!r} must be a scalar")
        actions.append(
            {
                "action_type": action_type.lower(),
                "target": target.strip(),
                "fields": fields,
            }
        )
    return actions


def _request(
    *,
    endpoint: str,
    api_key: str,
    model: str,
    prompt: str,
    timeout: float,
    max_tokens: int,
) -> str:
    payload = {
        "model": model,
        "temperature": 0,
        "max_tokens": max_tokens,
        "stream": False,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": prompt},
        ],
    }
    request = urllib.request.Request(
        endpoint,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
            "User-Agent": "shadow-eval-example/1.0",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:200]
        retry_after: float | None = None
        header = exc.headers.get("Retry-After") if exc.headers else None
        if header:
            try:
                retry_after = float(header)
            except ValueError:
                retry_after = None
        if retry_after is None and exc.code == 429:
            retry_after = 20.0
        raise _RequestError(f"HTTP {exc.code}: {detail}", retry_after) from exc
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
        raise _RequestError(f"request failed: {exc}") from exc

    try:
        content = body["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as exc:
        raise RuntimeError("response lacks choices[0].message.content") from exc
    return str(content)


def _cache_path(cache_dir: Path, model: str, case_id: str) -> Path:
    return cache_dir / _model_slug(model) / f"{case_id}.json"


def _cache_key(model: str, ticket: dict[str, Any]) -> str:
    payload = {
        "prompt_version": PROMPT_VERSION,
        "model": model,
        "ticket": ticket,
    }
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")
    ).hexdigest()


def _read_cache(path: Path, key: str) -> str | None:
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(data, dict) or data.get("key") != key:
        return None
    response = data.get("response")
    return response if isinstance(response, str) else None


def _write_cache(path: Path, key: str, response: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps({"key": key, "response": response}, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )


def _load_tickets(path: Path) -> list[dict[str, Any]]:
    tickets: list[dict[str, Any]] = []
    for line_no, line in enumerate(
        path.read_text(encoding="utf-8").splitlines(), start=1
    ):
        if not line.strip():
            continue
        try:
            record = json.loads(line)
        except json.JSONDecodeError as exc:
            raise SystemExit(f"error: {path}:{line_no}: invalid JSON: {exc}") from exc
        if not isinstance(record, dict):
            raise SystemExit(f"error: {path}:{line_no}: expected a JSON object")
        if record.get("_type") == "metadata":
            continue
        missing = [
            key
            for key in (
                "case_id",
                "customer_message",
                "order_id",
                "order_amount",
                "delivered_date",
            )
            if key not in record
        ]
        if missing:
            raise SystemExit(
                f"error: {path}:{line_no}: missing key(s): {', '.join(missing)}"
            )
        tickets.append(record)
    return tickets


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tickets", type=Path, default=BASE_DIR / "tickets.jsonl")
    parser.add_argument("--out", type=Path, default=BASE_DIR / "agent.jsonl")
    parser.add_argument("--cache-dir", type=Path, default=BASE_DIR / ".cache")
    parser.add_argument("--limit", type=int, default=50)
    parser.add_argument("--timeout", type=float, default=60.0)
    parser.add_argument("--max-tokens", type=int, default=1024)
    parser.add_argument(
        "--retries",
        type=int,
        default=2,
        help="additional attempts after the first request fails",
    )
    args = parser.parse_args()

    base_url = _required_env("SHADOW_EVAL_AGENT_BASE_URL")
    api_key = _required_env("SHADOW_EVAL_AGENT_API_KEY")
    model = _required_env("SHADOW_EVAL_AGENT_MODEL")
    endpoint = _endpoint(base_url)

    tickets = _load_tickets(args.tickets)
    selected = tickets[: max(args.limit, 0)]
    actions: list[dict[str, Any]] = []
    failures = 0

    for index, ticket in enumerate(selected, start=1):
        case_id = str(ticket["case_id"])
        key = _cache_key(model, ticket)
        cache_path = _cache_path(args.cache_dir, model, case_id)
        cached = _read_cache(cache_path, key)
        if cached is not None:
            try:
                parsed = _parse_actions(cached)
            except (ValueError, json.JSONDecodeError):
                cached = None
            else:
                actions.extend(
                    {
                        "case_id": case_id,
                        "action_type": action["action_type"],
                        "target": action["target"],
                        "fields": action["fields"],
                        "timestamp": f"{ticket['delivered_date']}T09:00:00+00:00",
                    }
                    for action in parsed
                )
                print(f"[{index}/{len(selected)}] {case_id}: cache hit")
                continue

        prompt = _ticket_prompt(ticket)
        last_error: Exception | None = None
        for attempt in range(args.retries + 1):
            try:
                response = _request(
                    endpoint=endpoint,
                    api_key=api_key,
                    model=model,
                    prompt=prompt,
                    timeout=args.timeout,
                    max_tokens=args.max_tokens,
                )
                parsed = _parse_actions(response)
            except (RuntimeError, ValueError, json.JSONDecodeError) as exc:
                last_error = exc
                if attempt < args.retries:
                    retry_after = getattr(exc, "retry_after", None)
                    delay = retry_after if retry_after is not None else 2 ** (attempt + 1)
                    print(
                        f"[{index}/{len(selected)}] {case_id}: "
                        f"retrying in {delay:g}s ({exc})"
                    )
                    time.sleep(delay)
                continue
            _write_cache(cache_path, key, response)
            actions.extend(
                {
                    "case_id": case_id,
                    "action_type": action["action_type"],
                    "target": action["target"],
                    "fields": action["fields"],
                    "timestamp": f"{ticket['delivered_date']}T09:00:00+00:00",
                }
                for action in parsed
            )
            print(f"[{index}/{len(selected)}] {case_id}: {len(parsed)} action(s)")
            break
        else:
            failures += 1
            print(f"[{index}/{len(selected)}] {case_id}: failed ({last_error})")

    metadata = {
        "_type": "metadata",
        "synthetic": True,
        "agent_model": model,
        "dataset": DATASET,
        "generator": "run_llm_agent.py",
        "prompt_version": PROMPT_VERSION,
        "limit": len(selected),
        "failures": failures,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(
        "\n".join(
            json.dumps(record, ensure_ascii=False)
            for record in [metadata, *actions]
        )
        + "\n",
        encoding="utf-8",
    )
    print(
        f"Wrote {len(actions)} action(s) for {len(selected)} ticket(s) to "
        f"{args.out}; failures: {failures}"
    )


if __name__ == "__main__":
    main()
