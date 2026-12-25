"""Integration tests verifying FastAPI + SQLite + FTS5 + ingestion + analysis flows."""

from pathlib import Path

from fastapi.testclient import TestClient
import pytest

from scripts.generate_dataset import generate_dataset


@pytest.mark.integration
def test_health_and_system_resources(api_client: TestClient) -> None:
    health = api_client.get("/api/v1/health")
    assert health.status_code == 200
    body = health.json()
    assert body["status"] == "ok"
    assert body["database_connected"] is True
    assert body["fts5_available"] is True
    assert body["low_memory_mode"] is True

    resources = api_client.get("/api/v1/system/resources")
    assert resources.status_code == 200
    res_body = resources.json()
    assert res_body["low_memory_mode"] is True
    assert res_body["psutil_available"] is True
    assert res_body["process_rss_mb"] is not None
    assert res_body["process_rss_mb"] > 0


@pytest.mark.integration
def test_full_phase1_api_round_trip(api_client: TestClient, tmp_path: Path) -> None:
    counts = generate_dataset(tmp_path / "gen", seed=42, total_transactions=300, scenario_count=30)
    gen_dir = tmp_path / "gen"

    # 1. Upload reference entities and accounts.
    with (gen_dir / "corporate_entities.csv").open("rb") as f:
        r1 = api_client.post("/api/v1/ingest/reference/entities", files={"file": ("corporate_entities.csv", f, "text/csv")})
    assert r1.status_code == 200
    assert r1.json()["ingestion_run"]["records_inserted"] == counts["corporate_entities"]

    with (gen_dir / "accounts.csv").open("rb") as f:
        r2 = api_client.post("/api/v1/ingest/reference/accounts", files={"file": ("accounts.csv", f, "text/csv")})
    assert r2.status_code == 200
    assert r2.json()["ingestion_run"]["records_inserted"] == counts["accounts"]

    # 2. Upload transactions.
    with (gen_dir / "transactions.csv").open("rb") as f:
        r3 = api_client.post("/api/v1/ingest/transactions", files={"file": ("transactions.csv", f, "text/csv")})
    assert r3.status_code == 200
    tx_run = r3.json()["ingestion_run"]
    assert tx_run["records_received"] == 300
    assert tx_run["records_inserted"] == counts["unique_transaction_ids"]
    assert tx_run["duplicates_skipped"] == counts["injected_duplicate_rows"]
    assert tx_run["malformed_count"] == 0

    # 3. Run deterministic analysis.
    analyze = api_client.post("/api/v1/transactions/analyze", json={})
    assert analyze.status_code == 200
    summary = analyze.json()
    assert summary["transactions_analyzed"] == counts["unique_transaction_ids"]
    assert summary["preserved_ingestion_findings"] == counts["injected_duplicate_rows"]
    assert summary["by_rule_code"]["INVALID_CORPORATE_ID"] > 0
    assert summary["by_rule_code"]["LEGAL_ENTITY_MISMATCH"] > 0
    assert summary["by_rule_code"]["DUPLICATE_TRANSACTION_ID"] == counts["injected_duplicate_rows"]
    assert summary["by_rule_code"]["MISSING_TRANSACTION_INFO"] > 0
    assert summary["by_rule_code"]["INVALID_ACCOUNT_REFERENCE"] > 0
    assert summary["by_rule_code"]["AMOUNT_INCONSISTENCY"] > 0
    assert summary["by_rule_code"]["DOWNSTREAM_PROCESSING_FAILURE"] > 0

    # 4. Paginated listing + filter for CORP102.
    listed = api_client.get("/api/v1/transactions?corporate_id=CORP102&limit=10&offset=0")
    assert listed.status_code == 200
    page = listed.json()
    assert page["total"] > 0
    assert len(page["items"]) <= 10
    first_tx_id = page["items"][0]["tx_id"]

    # 5. Fetch single transaction detail & verify 404 handling.
    detail = api_client.get(f"/api/v1/transactions/{first_tx_id}")
    assert detail.status_code == 200
    assert detail.json()["tx_id"] == first_tx_id

    missing = api_client.get("/api/v1/transactions/TX-DOES-NOT-EXIST")
    assert missing.status_code == 404

    # 6. Findings endpoint supports filtering.
    findings = api_client.get("/api/v1/transactions/findings?rule_code=LEGAL_ENTITY_MISMATCH&limit=20")
    assert findings.status_code == 200
    assert findings.json()["total"] > 0

    # 7. Ingestion runs audit history.
    runs = api_client.get("/api/v1/ingest/runs")
    assert runs.status_code == 200
    assert runs.json()["total"] == 3


@pytest.mark.integration
def test_upload_rejects_non_csv_file(api_client: TestClient) -> None:
    resp = api_client.post(
        "/api/v1/ingest/transactions",
        files={"file": ("notes.txt", b"hello", "text/plain")},
    )
    assert resp.status_code == 400
