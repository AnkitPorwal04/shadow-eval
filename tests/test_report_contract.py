from __future__ import annotations

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from shadow_eval.config import NormalizerConfig, Policy
from shadow_eval.demo import run_demo
from shadow_eval.models import Action, InputMetadata, Source, Thresholds
from shadow_eval.pipeline import RunResult, evaluate
from shadow_eval.report import build_payload, render_markdown
from shadow_eval.report_schema import REPORT_SCHEMA_VERSION, JudgeStatistics, ReportPayload

ROOT = Path(__file__).resolve().parents[1]
SCHEMA_PATH = ROOT / "docs" / "report.schema.json"


def _expected_schema() -> dict:
    schema = ReportPayload.model_json_schema()
    schema["$schema"] = "https://json-schema.org/draft/2020-12/schema"
    schema["$id"] = (
        "https://raw.githubusercontent.com/farhan-t-dev/shadow-eval/main/docs/report.schema.json"
    )
    return schema


def test_published_schema_matches_pydantic_model() -> None:
    published = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    assert published == _expected_schema()
    assert published["properties"]["schema_version"]["const"] == REPORT_SCHEMA_VERSION


def test_demo_report_matches_contract(tmp_path: Path) -> None:
    report_dir = tmp_path / "report"
    run_demo(data_dir=tmp_path / "data", report_dir=report_dir)
    raw = json.loads((report_dir / "report.json").read_text(encoding="utf-8"))
    parsed = ReportPayload.model_validate(raw)
    assert parsed.schema_version == "1.0"
    assert parsed.metadata.synthetic is True
    assert parsed.metrics.aligned_pairs > 0


def test_report_with_llm_judge_statistics_matches_contract() -> None:
    agent = [
        Action(
            case_id="c1",
            source=Source.AGENT,
            action_type="reply",
            target="customer",
            fields={"text": "Hello"},
        )
    ]
    human = [
        Action(
            case_id="c1",
            source=Source.HUMAN,
            action_type="reply",
            target="customer",
            fields={"text": "Hi there"},
        )
    ]
    evaluation = evaluate(
        agent,
        human,
        policy=Policy(),
        thresholds=Thresholds(min_cases=1, min_aligned_pairs=1),
        normalizers=NormalizerConfig(),
        agent_metadata=InputMetadata(synthetic=True, agent_model="agent-a"),
        human_metadata=InputMetadata(synthetic=True),
    )
    evaluation = evaluation.model_copy(
        update={
            "judge_statistics": {
                "requests": 1,
                "retries": 0,
                "cache_hits": 0,
                "cache_misses": 1,
            }
        }
    )
    payload = build_payload(
        RunResult(evaluation=evaluation, agent_path="agent.jsonl", human_path="human.jsonl")
    )
    parsed = ReportPayload.model_validate(payload)
    assert parsed.metadata.judge_statistics == JudgeStatistics(
        requests=1,
        retries=0,
        cache_hits=0,
        cache_misses=1,
    )
    assert "Judge HTTP attempts" in render_markdown(payload)


def test_report_rejects_invalid_judge_statistics_keys() -> None:
    evaluation = evaluate(
        [],
        [],
        policy=Policy(),
        thresholds=Thresholds(min_cases=1, min_aligned_pairs=1),
        normalizers=NormalizerConfig(),
        agent_metadata=InputMetadata(synthetic=True),
        human_metadata=InputMetadata(synthetic=True),
    )
    evaluation = evaluation.model_copy(
        update={
            "judge_statistics": {
                "http_attempts": 1,
                "retries": 0,
                "cache_hits": 0,
                "cache_misses": 1,
            }
        }
    )
    payload = build_payload(
        RunResult(evaluation=evaluation, agent_path="agent.jsonl", human_path="human.jsonl")
    )
    with pytest.raises(ValidationError):
        ReportPayload.model_validate(payload)


def test_report_with_reviewer_baseline_matches_contract() -> None:
    action_a = Action(
        case_id="c1",
        source=Source.AGENT,
        action_type="reply",
        target="customer",
        fields={"text": "Done"},
    )
    action_h1 = Action(
        case_id="c1",
        source=Source.HUMAN,
        action_type="reply",
        target="customer",
        fields={"text": "Done"},
    )
    action_h2 = Action(
        case_id="c1",
        source=Source.HUMAN,
        action_type="reply",
        target="customer",
        fields={"text": "Done"},
    )
    evaluation = evaluate(
        [action_a],
        [action_h1],
        policy=Policy(),
        thresholds=Thresholds(min_cases=1, min_aligned_pairs=1),
        normalizers=NormalizerConfig(),
        reviewer_logs=[("h1.jsonl", [action_h1]), ("h2.jsonl", [action_h2])],
        agent_metadata=InputMetadata(synthetic=True),
        human_metadata=InputMetadata(synthetic=True),
    )
    payload = build_payload(
        RunResult(evaluation=evaluation, agent_path="agent.jsonl", human_path="h1.jsonl")
    )
    parsed = ReportPayload.model_validate(payload)
    assert parsed.reviewer_baseline is not None
    assert len(parsed.reviewer_baseline.reviewers) == 2


def test_report_with_undefined_zero_denominator_metrics_matches_contract() -> None:
    evaluation = evaluate(
        [],
        [],
        policy=Policy(),
        thresholds=Thresholds(min_cases=1, min_aligned_pairs=1),
        normalizers=NormalizerConfig(),
        agent_metadata=InputMetadata(synthetic=True),
        human_metadata=InputMetadata(synthetic=True),
    )
    payload = build_payload(
        RunResult(evaluation=evaluation, agent_path="agent.jsonl", human_path="human.jsonl")
    )
    parsed = ReportPayload.model_validate(payload)
    assert parsed.metrics.match.rate is None
    assert parsed.metrics.unsafe.rate is None
    assert parsed.metrics.missed.rate is None
    assert parsed.metrics.extra.rate is None
    assert parsed.verdict.verdict.value == "INSUFFICIENT_DATA"
