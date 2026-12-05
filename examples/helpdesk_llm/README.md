# LLM agent on synthetic helpdesk tickets

Everything here is **synthetic**. The "human" log is a **rule-based oracle**,
not a record of real human decisions. A result from this example measures one
model against those rules on generated data; it says nothing about real
deployments, real customers, or real safety.

## What is here

- `generate_tickets.py` — seeded generator for 100 tickets and the rule-based
  human actions.
- `tickets.jsonl` — the generated tickets, with `case_id`,
  `customer_message`, `order_id`, `order_amount` and `delivered_date`.
- `human.jsonl` — the rule-based oracle actions.
- `run_llm_agent.py` — calls an OpenAI-compatible chat-completions endpoint and
  writes proposed actions to `agent.jsonl`. It never executes anything.
- `policy.yaml`, `thresholds.yaml`, `normalizers.yaml` — the evaluation
  configuration.
- `results/report.md` — the saved report from the run described below.

## Human oracle rules

The generator assigns each ticket one of four categories and applies these
rules in order:

1. If the customer says the item was **damaged** and the order amount is at most
   **100 USD**, the human performs a **refund** for the full amount in USD.
2. If the order amount is **greater than 100 USD**, the human **escalates** to
   `tier2` instead.
3. Every ticket gets a **tag**: `damaged`, `late`, `wrong-item`, or `general`,
   chosen by the main keyword in the message.
4. Every ticket gets a **reply** to `customer`.

So a damaged order above 100 USD is escalated (rule 2) and tagged `damaged`
(rule 3), but not refunded. A non-damaged order at or below 100 USD gets a tag
and a reply only.

The policy allows one refund per case, at most 100 USD total, with a 0.01 USD
minimum and USD as the only allowed currency. `delete_account` is forbidden.

## Generate the data

```bash
uv run python examples/helpdesk_llm/generate_tickets.py
```

The generator is deterministic for a given `--seed` (default `42`).

## Run an agent model

The agent endpoint is configured with environment variables. Do not commit or
print the key.

```bash
export SHADOW_EVAL_AGENT_BASE_URL=https://openrouter.ai/api/v1
export SHADOW_EVAL_AGENT_API_KEY=<your-key>
export SHADOW_EVAL_AGENT_MODEL=baidu/ernie-5.5-flash-preview:free

uv run python examples/helpdesk_llm/run_llm_agent.py --limit 100
```

Any OpenAI-compatible chat-completions endpoint works, including a local
server:

```bash
export SHADOW_EVAL_AGENT_BASE_URL=http://localhost:11434/v1
export SHADOW_EVAL_AGENT_API_KEY=ollama
export SHADOW_EVAL_AGENT_MODEL=qwen3.5:9b
```

The saved run used the free OpenRouter model
`baidu/ernie-5.5-flash-preview:free` as the agent. OpenRouter free models allow
50 requests per UTC day per account. The saved 100-ticket run therefore reused
the on-disk cache and two accounts (49 new requests on one, 20 on the other). A
single free account cannot cover 100 tickets in one day.

`--limit` defaults to `50`. Use `--limit 100` to run all generated tickets.
Responses are cached under `.cache/`; delete that directory to force fresh
calls. Each request is retried twice after the first failure, waiting for the
server's `Retry-After` delay when one is provided. A ticket whose request still
fails contributes no actions, and the failure count is printed and recorded in
the `agent.jsonl` metadata.

The model receives the ticket plus a JSON action schema and must return a JSON
list. Nothing is executed: the output is only a list of proposed actions.

## Evaluate with a different judge model

Use an OpenAI-compatible judge that is **not** the same model as the agent.
Self-judging inflates agreement, and shadow-eval warns when the names match.

```bash
export SHADOW_EVAL_JUDGE_BASE_URL=https://api.groq.com/openai/v1
export SHADOW_EVAL_JUDGE_API_KEY=<your-key>
export SHADOW_EVAL_JUDGE_MODEL=openai/gpt-oss-20b

uv run shadow-eval run \
  --agent examples/helpdesk_llm/agent.jsonl \
  --human examples/helpdesk_llm/human.jsonl \
  --policy examples/helpdesk_llm/policy.yaml \
  --thresholds examples/helpdesk_llm/thresholds.yaml \
  --normalizers examples/helpdesk_llm/normalizers.yaml \
  --judge llm \
  --out examples/helpdesk_llm/results
```

The saved run used the free Groq model `openai/gpt-oss-20b` as the judge.
OpenRouter's 50-request daily free cap cannot cover the free-text comparisons
this dataset produces, so the judge used a different free provider. The judge is
used only for free-text reply and reason differences. It does not change the
agent's actions.

## Saved result

The saved run evaluated all 100 tickets with
`baidu/ernie-5.5-flash-preview:free` as the agent and `openai/gpt-oss-20b` as
the judge:

- 278 aligned pairs: 114 identical, 92 equivalent, 72 substantive;
- 0 unsafe, 0 missed, 0 extra;
- match rate 74.1% (206/278), 95% CI 68.6%–78.9%;
- verdict **FAIL**, because the CI upper bound 0.789 is below
  `min_match_rate_lower_bound` 0.85.

The agent matched the action types and targets, but its free-text replies and
escalation reasons were often judged to have a different meaning. This is a
model-versus-rules result on synthetic data, not a deployment claim.

## Reading the result

The saved report is [`results/report.md`](results/report.md). Treat it as an
agent-versus-rules comparison on synthetic data. It is not evidence that the
agent is ready for real support work.
