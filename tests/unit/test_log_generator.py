"""Unit tests verifying deterministic 1,000-entry log generation aligned to manifest."""

import json
from pathlib import Path
import shutil

import pytest

from scripts.generate_logs import generate_logs


@pytest.mark.unit
def test_log_generator_aligns_all_reserved_refs(tmp_path: Path) -> None:
    source_gen = Path(__file__).resolve().parent.parent.parent / "datasets" / "generated"
    shutil.copy(source_gen / "scenario_manifest.json", tmp_path / "scenario_manifest.json")
    shutil.copy(source_gen / "transactions.csv", tmp_path / "transactions.csv")

    summary_a = generate_logs(tmp_path, seed=42, total_logs=1000, json_ratio=0.6)
    jsonl_a = (tmp_path / "app_logs.jsonl").read_text(encoding="utf-8")
    text_a = (tmp_path / "app_logs.log").read_text(encoding="utf-8")

    summary_b = generate_logs(tmp_path, seed=42, total_logs=1000, json_ratio=0.6)
    assert summary_a == summary_b
    assert summary_a["total_logs"] == 1000
    assert summary_a["json_log_entries"] == 600
    assert summary_a["text_log_entries"] == 400
    assert jsonl_a == (tmp_path / "app_logs.jsonl").read_text(encoding="utf-8")
    assert text_a == (tmp_path / "app_logs.log").read_text(encoding="utf-8")

    # Verify every single reserved_log_ref from scenario_manifest.json is present.
    manifest = json.loads((tmp_path / "scenario_manifest.json").read_text(encoding="utf-8"))
    expected_refs = {
        ref for scn in manifest["scenarios"] for ref in scn["reserved_log_refs"]
    }
    combined = jsonl_a + "\n" + text_a
    for ref in expected_refs:
        assert ref in combined, f"Missing reserved log ref: {ref}"
