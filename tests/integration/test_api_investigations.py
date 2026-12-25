"""Integration tests for Phase 4 incidents, investigations, reports, and approval APIs."""

from pathlib import Path

from fastapi.testclient import TestClient
import pytest


@pytest.mark.integration
def test_end_to_end_incident_detection_investigation_and_approval(api_client: TestClient) -> None:
    root = Path(__file__).resolve().parent.parent.parent
    gen = root / "datasets" / "generated"
    docs = root / "datasets" / "documentation"

    # Ingest reference data, transactions, logs, and FTS5 documents.
    for ep, name in (
        ("/api/v1/ingest/reference/entities", "corporate_entities.csv"),
        ("/api/v1/ingest/reference/accounts", "accounts.csv"),
        ("/api/v1/ingest/transactions", "transactions.csv"),
    ):
        with (gen / name).open("rb") as f:
            assert api_client.post(ep, files={"file": (name, f, "text/csv")}).status_code == 200

    assert api_client.post("/api/v1/transactions/analyze", json={}).status_code == 200

    for name in ("app_logs.jsonl", "app_logs.log"):
        with (gen / name).open("rb") as f:
            assert api_client.post("/api/v1/ingest/logs", files={"file": (name, f, "text/plain")}).status_code == 200

    for fname, doc_id, svc in (
        ("doc_003_legal_entity_mismatch_runbook.pdf", "DOC-003", "entity-routing-service"),
        ("doc_004_merger_entity_mapping_guide.txt", "DOC-004", "entity-routing-service"),
    ):
        with (docs / fname).open("rb") as f:
            r = api_client.post(
                f"/api/v1/ingest/documents?doc_id={doc_id}&service={svc}",
                files={"file": (fname, f, "application/octet-stream")},
            )
            assert r.status_code == 200

    # 1. Auto-detect incidents (idempotent on second call).
    det1 = api_client.post("/api/v1/incidents/detect")
    assert det1.status_code == 200
    assert det1.json()["incidents_created"] > 0

    det2 = api_client.post("/api/v1/incidents/detect")
    assert det2.status_code == 200
    assert det2.json()["incidents_created"] == 0
    assert det2.json()["incidents_skipped_existing"] == det1.json()["incidents_created"]

    # Pick a CORP102 legal entity mismatch incident.
    inc_list = api_client.get("/api/v1/incidents?corporate_id=CORP102&category=legal_entity_mismatch")
    assert inc_list.status_code == 200
    assert inc_list.json()["total"] >= 1
    inc = inc_list.json()["items"][0]

    # 2. Check Ollama status endpoint returns structured response without crashing.
    oll = api_client.get("/api/v1/investigations/ollama/status")
    assert oll.status_code == 200
    assert "reachable" in oll.json()

    # 3. Run investigation (deterministic fallback mode — no Ollama dependency in CI tests).
    inv_resp = api_client.post(
        "/api/v1/investigations/run",
        json={
            "incident_id": inc["incident_id"],
            "query": inc["query"],
            "corporate_id": "CORP102",
            "use_llm": False,
            "top_k_docs": 3,
        },
    )
    assert inv_resp.status_code == 200
    report = inv_resp.json()
    assert report["synthesis_mode"] == "deterministic_fallback"
    assert report["error_category"] == "legal_entity_mismatch"
    assert report["approval_status"] == "pending_approval"
    assert len(report["affected_transaction_ids"]) > 0
    assert len(report["documentation_references"]) >= 1
    assert report["confidence"]["score"] > 0.4
    inv_id = report["investigation_id"]

    # 4. Inspect full investigation detail with 3 sequential steps.
    detail = api_client.get(f"/api/v1/investigations/{inv_id}")
    assert detail.status_code == 200
    steps = detail.json()["steps"]
    assert [s["agent_name"] for s in steps] == [
        "triage_agent",
        "evidence_investigation_agent",
        "root_cause_analysis_agent",
    ]

    # 5. Record rejection then approval decision audit trail.
    dec1 = api_client.post(
        f"/api/v1/investigations/{inv_id}/decision",
        json={"decision": "rejected", "reviewer": "lead.eng", "feedback": "Need canary plan first."},
    )
    assert dec1.status_code == 200

    dec2 = api_client.post(
        f"/api/v1/investigations/{inv_id}/decision",
        json={"decision": "approved", "reviewer": "lead.eng", "feedback": "Approved after review."},
    )
    assert dec2.status_code == 200

    detail_after = api_client.get(f"/api/v1/investigations/{inv_id}").json()
    assert detail_after["approval_status"] == "approved"
    assert len(detail_after["approval_history"]) == 2
    assert api_client.get(f"/api/v1/incidents/{inc['incident_id']}").json()["status"] == "closed"

    # 6. 404 checks.
    assert api_client.get("/api/v1/incidents/INC-MISSING").status_code == 404
    assert api_client.get("/api/v1/investigations/INV-MISSING").status_code == 404


@pytest.mark.integration
def test_ollama_status_reports_last_real_inference_and_auto_analyze(
    api_client: TestClient, temp_db_session
) -> None:
    from backend.database.models import Investigation

    # Initially no ollama_llm run exists -> last_successful_inference_at must be None.
    s1 = api_client.get("/api/v1/investigations/ollama/status")
    assert s1.status_code == 200
    assert s1.json()["target_model"] == "qwen2.5:3b"
    assert s1.json()["last_successful_inference_at"] is None

    # Persist an ollama_llm investigation record and verify status reports real timestamp/model.
    temp_db_session.add(
        Investigation(
            investigation_id="INV-TEST-OLLAMA",
            query="Test query",
            synthesis_mode="ollama_llm",
            model_name="qwen2.5:3b",
            is_mock=False,
            state="awaiting_approval",
            error_category="api_failure",
            approval_status="pending_approval",
            confidence_score=0.9,
            confidence_label="HIGH",
        )
    )
    temp_db_session.commit()

    s2 = api_client.get("/api/v1/investigations/ollama/status")
    assert s2.status_code == 200
    assert s2.json()["last_successful_inference_at"] is not None
    assert s2.json()["last_inference_model"] == "qwen2.5:3b"

    # Verify auto_analyze=true runs deterministic rules immediately on CSV upload.
    csv_bytes = (
        b"tx_id,corporate_id,legal_entity_code,account_id,amount,expected_amount,currency,status,error_code,correlation_id,downstream_service,tx_timestamp,payload_json\n"
        b"TX-AUTO-1,CORP999,LE-XX,ACC-XX,100.0,100.0,USD,FAILED,ERR_CORP_NOT_FOUND,CORR-A1,entity-validation-service,2026-12-25T10:00:00+00:00,{}\n"
    )
    up = api_client.post(
        "/api/v1/ingest/transactions?auto_analyze=true",
        files={"file": ("auto.csv", csv_bytes, "text/csv")},
    )
    assert up.status_code == 200
    findings = api_client.get("/api/v1/transactions/findings?tx_id=TX-AUTO-1")
    assert findings.status_code == 200
    assert findings.json()["total"] >= 1
