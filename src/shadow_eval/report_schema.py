"""Versioned Pydantic contract for ``report.json`` payloads.

Exported to ``docs/report.schema.json`` via ``ReportPayload.model_json_schema()``
so downstream consumers can validate reports or generate typed clients without
introducing an extra schema dependency.

Compatibility policy for ``schema_version``:
- Validation is strict (``extra="forbid"``, exact ``Literal["1.0"]``
  ``schema_version``), so consumers should validate against the schema matching
  their report's ``schema_version``.
- Major bump (e.g. ``1.0`` -> ``2.0``): removing or renaming fields, changing a
  field's type, or tightening an enum/required constraint.
- Minor bump (e.g. ``1.0`` -> ``1.1``): adding optional fields under a new
  schema version snapshot.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from shadow_eval.models import (
    CanarySample,
    Label,
    Metrics,
    ReviewerBaseline,
    Scalar,
    Source,
    Thresholds,
    VerdictResult,
)

REPORT_SCHEMA_VERSION = "1.0"


class ToolInfo(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    version: str


class ReportInputs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    agent: str
    human: str
    baseline: str | None = None


class JudgeStatistics(BaseModel):
    model_config = ConfigDict(extra="forbid")

    requests: int
    retries: int
    cache_hits: int
    cache_misses: int


class ReportMetadata(BaseModel):
    model_config = ConfigDict(extra="forbid")

    synthetic: bool
    dataset: str | None = None
    agent_model: str | None = None
    judge: str
    judge_model: str | None = None
    seed: int
    judge_statistics: JudgeStatistics | None = None


class ReportActionView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source: Source
    action_type: str
    target: str
    fields: dict[str, Scalar] = Field(default_factory=dict)
    timestamp: str | None = None


class ReportPairView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: Label
    reasons: list[str]
    diff_fields: list[str]
    unjudged: bool
    agent: ReportActionView | None = None
    human: ReportActionView | None = None


class ReportCaseView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    case_id: str
    labels: list[Label]
    pairs: list[ReportPairView]


class ReportPayload(BaseModel):
    """Machine-readable contract for ``report.json`` (schema version ``1.0``)."""

    model_config = ConfigDict(extra="forbid")

    schema_version: Literal["1.0"] = REPORT_SCHEMA_VERSION
    tool: ToolInfo
    generated_at: str
    inputs: ReportInputs
    metadata: ReportMetadata
    verdict: VerdictResult
    thresholds: Thresholds
    metrics: Metrics
    label_order: list[Label]
    cases: list[ReportCaseView]
    canary: CanarySample
    limitations: list[str]
    warnings: list[str]
    notes: list[str]
    reviewer_baseline: ReviewerBaseline | None = None
