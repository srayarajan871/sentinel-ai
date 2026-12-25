"""Integration test for the real benchmark artifacts API endpoint."""

from fastapi.testclient import TestClient
import pytest


@pytest.mark.integration
def test_benchmarks_endpoint_serves_real_artifacts(api_client: TestClient) -> None:
    resp = api_client.get("/api/v1/evaluation/benchmarks")
    assert resp.status_code == 200
    body = resp.json()
    assert "verification_matrix" in body
    assert len(body["verification_matrix"]) >= 4
    assert body["phase1_profile"]["memory_mb"]["peak_observed_rss_mb"] > 0
    assert body["phase2_profile"]["dataset"]["total_logs"] == 1000
    assert body["phase3_retrieval"]["retrieval_evaluation"]["modes"]["fts"]["mrr"] == 0.85
    assert body["phase4_investigation"]["scenario_count"] == 30
    assert body["phase5_ollama"]["ollama_llm_succeeded"] == 5
    assert body["phase5_ollama"]["ungrounded_citations_stripped"] == 0
