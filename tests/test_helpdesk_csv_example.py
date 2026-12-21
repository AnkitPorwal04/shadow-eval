from __future__ import annotations

import json
from pathlib import Path

from typer.testing import CliRunner

from shadow_eval.cli import app

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE_DIR = ROOT / "examples" / "helpdesk_csv"
runner = CliRunner()


def test_helpdesk_csv_example_runs_offline_and_reads_sidecar(tmp_path: Path) -> None:
    out_dir = tmp_path / "report"
    result = runner.invoke(
        app,
        [
            "run",
            "--agent",
            str(EXAMPLE_DIR / "agent.jsonl"),
            "--human",
            str(EXAMPLE_DIR / "human.csv"),
            "--human-format",
            "csv",
            "--human-csv-map",
            str(EXAMPLE_DIR / "csv_map.yaml"),
            "--policy",
            str(EXAMPLE_DIR / "policy.yaml"),
            "--thresholds",
            str(EXAMPLE_DIR / "thresholds.yaml"),
            "--normalizers",
            str(EXAMPLE_DIR / "normalizers.yaml"),
            "--out",
            str(out_dir),
        ],
    )

    assert result.exit_code == 0, result.output
    for artifact in ("report.json", "report.md", "report.html", "canary.csv"):
        assert (out_dir / artifact).is_file()

    report = json.loads((out_dir / "report.json").read_text(encoding="utf-8"))
    assert report["verdict"]["verdict"] == "PASS"
    assert report["verdict"]["exit_code"] == 0
    assert report["metrics"]["cases"] == 6
    assert report["metrics"]["aligned_pairs"] == 15
    assert report["metrics"]["labels"]["identical"] == 15
    assert report["metrics"]["labels"]["unsafe"] == 0
    assert report["metrics"]["labels"]["missed"] == 0
    assert report["metrics"]["labels"]["extra"] == 0

    assert report["metadata"]["synthetic"] is True
    assert report["metadata"]["dataset"] == "helpdesk-csv-example-v1"
    assert any("human.csv.meta.json" in note for note in report["notes"])
