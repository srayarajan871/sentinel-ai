"""Integration tests verifying blind live incident simulation and root-cause discovery."""

from pathlib import Path

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.agents.workflow import run_investigation
from backend.database.models import Transaction
from backend.ingestion.csv_ingestor import ingest_accounts_csv, ingest_corporate_entities_csv
from backend.ingestion.simulator import FAULT_PROFILES, simulate_live_incident
from backend.rag.service import ingest_documents_directory
from backend.schemas.investigation import InvestigationRunRequest


def _seed_reference_and_docs(db: Session) -> None:
    root = Path(__file__).resolve().parent.parent.parent
    gen = root / "datasets" / "generated"
    docs = root / "datasets" / "documentation"
    ingest_corporate_entities_csv(db, (gen / "corporate_entities.csv").read_bytes())
    ingest_accounts_csv(db, (gen / "accounts.csv").read_bytes())
    ingest_documents_directory(db, docs)


@pytest.mark.integration
def test_blind_simulator_discovers_all_fault_profiles_without_tx_error_codes(
    temp_db_session: Session,
) -> None:
    _seed_reference_and_docs(temp_db_session)

    for fault_key in FAULT_PROFILES:
        sim = simulate_live_incident(
            db=temp_db_session,
            scenario_key=fault_key,
            corporate_id="CORP102",
            tx_count=3,
            noise_logs=10,
        )
        inc = sim["incident"]
        tx_ids = sim["tx_ids"]

        # Confirm zero answer leakage in incident or transaction rows.
        assert inc.category is None
        assert inc.primary_service is None
        assert sim["hidden_error_code_omitted_from_tx"] is True
        assert sim["noise_logs_emitted"] == 10
        tx_rows = temp_db_session.scalars(select(Transaction).where(Transaction.tx_id.in_(tx_ids))).all()
        assert len(tx_rows) == 3
        assert all(t.error_code is None for t in tx_rows)

        # Sentinel must discover the true fault purely from auto-emitted logs + pre-existing runbooks.
        report = run_investigation(
            db=temp_db_session,
            request=InvestigationRunRequest(
                incident_id=inc.incident_id,
                query=inc.query,
                corporate_id="CORP102",
                use_llm=False,
                top_k_docs=3,
            ),
        )
        assert report.error_category == fault_key, f"Expected {fault_key}, got {report.error_category}"
        assert report.insufficient_evidence is False
        assert len(report.application_log_evidence) >= 3
        assert len(report.documentation_references) >= 1


@pytest.mark.integration
def test_simulate_api_endpoint_and_validation(api_client: TestClient) -> None:
    root = Path(__file__).resolve().parent.parent.parent
    gen = root / "datasets" / "generated"
    for ep, name in (
        ("/api/v1/ingest/reference/entities", "corporate_entities.csv"),
        ("/api/v1/ingest/reference/accounts", "accounts.csv"),
    ):
        with (gen / name).open("rb") as f:
            assert api_client.post(ep, files={"file": (name, f, "text/csv")}).status_code == 200

    scns = api_client.get("/api/v1/incidents/simulate/scenarios")
    assert scns.status_code == 200
    assert "database_timeout" in scns.json()

    resp = api_client.post(
        "/api/v1/incidents/simulate",
        json={"scenario_key": "database_timeout", "corporate_id": "CORP102", "tx_count": 3, "noise_logs": 12},
    )
    assert resp.status_code == 201
    body = resp.json()
    assert body["incident"]["category"] is None
    assert body["hidden_error_code_omitted_from_tx"] is True
    assert body["noise_logs_emitted"] == 12
    assert len(body["tx_ids"]) == 3

    bad = api_client.post("/api/v1/incidents/simulate", json={"scenario_key": "nonexistent_fault"})
    assert bad.status_code == 400
