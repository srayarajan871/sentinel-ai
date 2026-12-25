"""Integration tests for Phase 2 log ingestion, stats, grouping, and correlation APIs."""

import json
from pathlib import Path

from fastapi.testclient import TestClient
import pytest


@pytest.mark.integration
def test_log_ingestion_dedup_malformed_and_correlation(api_client: TestClient) -> None:
    dataset_dir = Path(__file__).resolve().parent.parent.parent / "datasets" / "generated"

    # Load reference entities, accounts, and transactions so correlation joins full evidence.
    for ep, name in (
        ("/api/v1/ingest/reference/entities", "corporate_entities.csv"),
        ("/api/v1/ingest/reference/accounts", "accounts.csv"),
        ("/api/v1/ingest/transactions", "transactions.csv"),
    ):
        with (dataset_dir / name).open("rb") as f:
            resp = api_client.post(ep, files={"file": (name, f, "text/csv")})
        assert resp.status_code == 200

    assert api_client.post("/api/v1/transactions/analyze", json={}).status_code == 200

    # Mixed JSONL batch with one malformed line and one duplicate.
    jsonl_content = (
        '{"timestamp":"2026-12-01T08:05:00+00:00","level":"ERROR","service":"entity-validation-service","log_ref_id":"LOG-T-1","correlation_id":"CORR-001-001","tx_id":"TX-000001","corporate_id":"CORP102","error_code":"ERR_CORP_NOT_FOUND","message":"Corp missing"}\n'
        '{"timestamp":"2026-12-01T08:05:00+00:00","level":"ERROR","service":"entity-validation-service","log_ref_id":"LOG-T-1","correlation_id":"CORR-001-001","tx_id":"TX-000001","corporate_id":"CORP102","error_code":"ERR_CORP_NOT_FOUND","message":"Corp missing"}\n'
        'bad unstructured line\n'
    )
    r_json = api_client.post(
        "/api/v1/ingest/logs",
        files={"file": ("sample.jsonl", jsonl_content.encode("utf-8"), "application/jsonl")},
    )
    assert r_json.status_code == 200
    body_json = r_json.json()
    assert body_json["ingestion_run"]["records_received"] == 3
    assert body_json["ingestion_run"]["records_inserted"] == 1
    assert body_json["ingestion_run"]["duplicates_skipped"] == 1
    assert body_json["ingestion_run"]["malformed_count"] == 1
    assert body_json["format_breakdown"] == {"json": 1}

    # Companion plain-text log sharing the same correlation ID.
    text_content = (
        '2026-12-01T08:05:09+00:00 [WARNING] [entity-validation-service] '
        'log_ref=LOG-T-2 corr=CORR-001-001 code=ERR_CORP_NOT_FOUND msg="Fallback retry exhausted"\n'
    )
    r_text = api_client.post(
        "/api/v1/ingest/logs",
        files={"file": ("sample.log", text_content.encode("utf-8"), "text/plain")},
    )
    assert r_text.status_code == 200
    assert r_text.json()["format_breakdown"] == {"text": 1}

    # Re-uploading identical text log should skip duplicate via ref/hash.
    r_text_dup = api_client.post(
        "/api/v1/ingest/logs",
        files={"file": ("sample.log", text_content.encode("utf-8"), "text/plain")},
    )
    assert r_text_dup.status_code == 200
    assert r_text_dup.json()["ingestion_run"]["duplicates_skipped"] == 1

    # Paginated listing & filter.
    listed = api_client.get("/api/v1/logs?raw_format=text&limit=10")
    assert listed.status_code == 200
    assert listed.json()["total"] == 1

    # Stats endpoint.
    stats = api_client.get("/api/v1/logs/stats")
    assert stats.status_code == 200
    assert stats.json()["total_logs"] == 2
    assert stats.json()["by_classification"] == {"error": 1, "warning": 1}

    # Related event groups.
    groups = api_client.get("/api/v1/logs/groups?min_events=2")
    assert groups.status_code == 200
    assert len(groups.json()) == 1
    assert groups.json()[0]["correlation_id"] == "CORR-001-001"
    assert groups.json()[0]["event_count"] == 2

    # Correlate by tx_id should pull BOTH the direct log and the sibling corr log!
    corr = api_client.get("/api/v1/logs/correlate/TX-000001")
    assert corr.status_code == 200
    cbody = corr.json()
    assert cbody["summary"]["total_logs_matched"] == 2
    assert cbody["summary"]["direct_tx_id_matches"] == 1
    assert cbody["summary"]["correlation_id_matches"] == 2
    assert len(cbody["matched_transactions"]) == 1
    assert len(cbody["transaction_findings"]) >= 1

    # 404 for unknown identifier.
    missing = api_client.get("/api/v1/logs/correlate/TX-999999")
    assert missing.status_code == 404


@pytest.mark.integration
def test_log_upload_rejects_unsupported_extension(api_client: TestClient) -> None:
    resp = api_client.post(
        "/api/v1/ingest/logs",
        files={"file": ("data.csv", b"a,b\n1,2\n", "text/csv")},
    )
    assert resp.status_code == 400


@pytest.mark.integration
def test_full_1000_log_dataset_correlates_all_scenarios(api_client: TestClient) -> None:
    dataset_dir = Path(__file__).resolve().parent.parent.parent / "datasets" / "generated"
    for ep, name in (
        ("/api/v1/ingest/reference/entities", "corporate_entities.csv"),
        ("/api/v1/ingest/reference/accounts", "accounts.csv"),
        ("/api/v1/ingest/transactions", "transactions.csv"),
    ):
        with (dataset_dir / name).open("rb") as f:
            assert api_client.post(ep, files={"file": (name, f, "text/csv")}).status_code == 200

    for name in ("app_logs.jsonl", "app_logs.log"):
        with (dataset_dir / name).open("rb") as f:
            r = api_client.post("/api/v1/ingest/logs", files={"file": (name, f, "text/plain")})
        assert r.status_code == 200
        assert r.json()["ingestion_run"]["malformed_count"] == 0

    stats = api_client.get("/api/v1/logs/stats").json()
    assert stats["total_logs"] == 1000
    assert stats["by_format"] == {"json": 600, "text": 400}

    manifest = json.loads((dataset_dir / "scenario_manifest.json").read_text(encoding="utf-8"))
    for scn in manifest["scenarios"]:
        tx_id = scn["transaction_ids"][0]
        corr_resp = api_client.get(f"/api/v1/logs/correlate/{tx_id}")
        assert corr_resp.status_code == 200
        assert corr_resp.json()["summary"]["total_logs_matched"] >= 1
