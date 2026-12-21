# Synthetic Helpdesk CSV Adapter Example

Everything here is **synthetic**. There is no real customer data and no network call.

This example demonstrates how to evaluate a spreadsheet-style **human CSV export** with custom column headers (`csv_map.yaml`) and dataset metadata (`human.csv.meta.json` sidecar) against a **JSONL agent log** (`agent.jsonl`) offline.

## Files

- `human.csv` — 6 synthetic helpdesk cases (15 actions) with custom headers (`Ticket ID`, `Action`, `Destination`, `Logged At`, `Refund Amount`, `Currency`, `Reply Body`, `Escalation Reason`).
- `human.csv.meta.json` — metadata sidecar marking `"synthetic": true` and `"dataset": "helpdesk-csv-example-v1"`.
- `csv_map.yaml` — maps those custom CSV headers to `shadow-eval`'s logical action columns and fields.
- `agent.jsonl` — synthetic proposed agent actions covering the same 6 cases.
- `policy.yaml`, `thresholds.yaml`, `normalizers.yaml` — minimal evaluation rules and tolerances.

## Run Offline

```bash
uv run shadow-eval run \
  --agent examples/helpdesk_csv/agent.jsonl \
  --human examples/helpdesk_csv/human.csv \
  --human-format csv \
  --human-csv-map examples/helpdesk_csv/csv_map.yaml \
  --policy examples/helpdesk_csv/policy.yaml \
  --thresholds examples/helpdesk_csv/thresholds.yaml \
  --normalizers examples/helpdesk_csv/normalizers.yaml \
  --out report/helpdesk-csv
```

This writes `report.json`, `report.md`, `report.html`, and `canary.csv` under `report/helpdesk-csv`.

## Expected Verdict

- **Verdict:** `PASS` (exit code `0`)
- **Cases with actions:** `6` (above `min_cases: 5`)
- **Aligned pairs:** `15` (above `min_aligned_pairs: 10`)
- **Match rate:** `100.0%` (`15/15` identical; Wilson 95% CI `79.6%`–`100.0%`, lower bound above `min_match_rate_lower_bound: 0.70`)
- **Unsafe / Missed / Extra:** `0` unsafe, `0` missed, `0` extra
- **Metadata note:** `read metadata sidecar human.csv.meta.json` appears in the report's human input notes, and `synthetic: true` is recorded for both inputs.

Because this is a tiny synthetic example designed to demonstrate CSV mapping and sidecar metadata, its thresholds are intentionally relaxed so the Wilson interval fits 6 cases. Do not treat this verdict as evidence of production readiness.
