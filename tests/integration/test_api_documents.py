"""Integration tests for Phase 3 document upload, listing, detail, and FTS5 search APIs."""

from pathlib import Path

from fastapi.testclient import TestClient
import pytest


@pytest.mark.integration
def test_document_upload_txt_and_pdf_and_search(api_client: TestClient) -> None:
    docs_dir = Path(__file__).resolve().parent.parent.parent / "datasets" / "documentation"

    # Upload one TXT doc and one PDF doc via HTTP API.
    with (docs_dir / "doc_001_invalid_corporate_id_runbook.txt").open("rb") as f:
        r_txt = api_client.post(
            "/api/v1/ingest/documents?doc_id=DOC-001&title=Invalid%20Corp%20Runbook&service=entity-validation-service",
            files={"file": ("doc_001_invalid_corporate_id_runbook.txt", f, "text/plain")},
        )
    assert r_txt.status_code == 200
    assert r_txt.json()["documents_indexed"] == ["DOC-001"]

    with (docs_dir / "doc_003_legal_entity_mismatch_runbook.pdf").open("rb") as f:
        r_pdf = api_client.post(
            "/api/v1/ingest/documents?doc_id=DOC-003&title=Legal%20Entity%20Runbook&service=entity-routing-service",
            files={"file": ("doc_003_legal_entity_mismatch_runbook.pdf", f, "application/pdf")},
        )
    assert r_pdf.status_code == 200
    assert r_pdf.json()["documents_indexed"] == ["DOC-003"]

    # Re-uploading identical doc skips duplicate via content hash.
    with (docs_dir / "doc_001_invalid_corporate_id_runbook.txt").open("rb") as f:
        r_dup = api_client.post(
            "/api/v1/ingest/documents?doc_id=DOC-001",
            files={"file": ("doc_001_invalid_corporate_id_runbook.txt", f, "text/plain")},
        )
    assert r_dup.status_code == 200
    assert r_dup.json()["ingestion_run"]["duplicates_skipped"] == 1

    # List & detail endpoints.
    listed = api_client.get("/api/v1/documents?limit=10")
    assert listed.status_code == 200
    assert listed.json()["total"] == 2

    detail = api_client.get("/api/v1/documents/DOC-003")
    assert detail.status_code == 200
    assert detail.json()["doc_type"] == "pdf"
    assert len(detail.json()["chunks"]) >= 1

    assert api_client.get("/api/v1/documents/DOC-999").status_code == 404

    # Search FTS5 against both TXT and PDF indexed content.
    s_pdf = api_client.get("/api/v1/documents/search?q=ERR_LEGAL_ENTITY_MISMATCH&mode=fts&top_k=3")
    assert s_pdf.status_code == 200
    assert s_pdf.json()["results"][0]["doc_id"] == "DOC-003"
    assert s_pdf.json()["results"][0]["retrieval_method"] == "fts5"

    # Vector index status endpoint (does not load model weights).
    idx_status = api_client.get("/api/v1/documents/index/status")
    assert idx_status.status_code == 200
    assert idx_status.json()["vector_backend"] == "numpy_cosine"
    assert idx_status.json()["model_currently_loaded"] is False


@pytest.mark.integration
def test_document_upload_rejects_unsupported_type(api_client: TestClient) -> None:
    resp = api_client.post(
        "/api/v1/ingest/documents",
        files={"file": ("bad.exe", b"nope", "application/octet-stream")},
    )
    assert resp.status_code == 400
