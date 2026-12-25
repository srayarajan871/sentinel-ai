"""Unit tests confirming deterministic dataset generation and ground-truth isolation."""

import json
from pathlib import Path

import pytest

from scripts.generate_dataset import generate_dataset


@pytest.mark.unit
def test_dataset_generator_is_deterministic(tmp_path: Path) -> None:
    dir_a = tmp_path / "run_a"
    dir_b = tmp_path / "run_b"

    counts_a = generate_dataset(dir_a, seed=42, total_transactions=2000, scenario_count=30)
    counts_b = generate_dataset(dir_b, seed=42, total_transactions=2000, scenario_count=30)

    assert counts_a == counts_b
    assert counts_a["transaction_rows"] == 2000
    assert counts_a["scenarios"] == 30
    assert counts_a["injected_duplicate_rows"] > 0

    for filename in (
        "corporate_entities.csv",
        "accounts.csv",
        "transactions.csv",
        "scenario_manifest.json",
        "ground_truth.json",
    ):
        assert (dir_a / filename).read_text(encoding="utf-8") == (dir_b / filename).read_text(
            encoding="utf-8"
        )

    manifest = json.loads((dir_a / "scenario_manifest.json").read_text(encoding="utf-8"))
    gt = json.loads((dir_a / "ground_truth.json").read_text(encoding="utf-8"))
    assert "EVALUATION ONLY" in gt["_isolation_warning"]
    assert len(manifest["scenarios"]) == 30
    assert len(gt["scenarios"]) == 30
    # Ensure Phase 1 does NOT prematurely write log or doc files.
    assert not (dir_a / "logs.jsonl").exists()
    assert not (dir_a / "documents").exists()
