"""Unit tests for sequential 3-agent workflow, mock LLM grounding, fallback, and confidence."""

import json
from pathlib import Path

import pytest
from sqlalchemy.orm import Session

from backend.agents.classifier import calculate_confidence, validate_cited_doc_ids
from backend.agents.workflow import record_approval_decision, run_investigation
from backend.core.ollama_client import LLMGenerationResult
from backend.ingestion.csv_ingestor import (
    ingest_accounts_csv,
    ingest_corporate_entities_csv,
    ingest_transactions_csv,
)
from backend.log_engine.ingestor import ingest_logs_stream
from backend.rag.service import ingest_documents_directory
from backend.schemas.investigation import ApprovalDecisionRequest, InvestigationRunRequest
from backend.transaction_engine.analyzer import run_transaction_analysis


class MockHallucinatingLLM:
    """Offline mock LLM returning valid JSON plus one ungrounded citation to test stripping."""

    model_name = "mock-qwen2.5:3b"
    is_mock = True

    def is_available(self) -> tuple[bool, str | None]:
        return True, None

    def generate_json(self, prompt: str, system_prompt: str = "") -> LLMGenerationResult:
        return LLMGenerationResult(
            text=json.dumps(
                {
                    "summary": "Mock LLM synthesized legal entity mismatch summary.",
                    "probable_root_cause": "Routing header legal_entity_code diverged from master record.",
                    "alternative_explanations": ["Stale client entity mapping cache."],
                    "cited_doc_ids": ["DOC-003", "DOC-999-HALLUCINATED"],
                }
            ),
            model_name=self.model_name,
            tokens_generated=42,
            is_mock=True,
        )


class UnavailableOllamaMock:
    """Simulates unreachable local Ollama instance."""

    model_name = "qwen2.5:3b"
    is_mock = False

    def is_available(self) -> tuple[bool, str | None]:
        return False, "ollama_unreachable: connection refused"

    def generate_json(self, prompt: str, system_prompt: str = "") -> LLMGenerationResult:
        raise AssertionError("Should not invoke generate_json when unavailable")


def _seed_full_db(db: Session) -> None:
    root = Path(__file__).resolve().parent.parent.parent
    gen = root / "datasets" / "generated"
    docs = root / "datasets" / "documentation"
    ingest_corporate_entities_csv(db, (gen / "corporate_entities.csv").read_bytes())
    ingest_accounts_csv(db, (gen / "accounts.csv").read_bytes())
    ingest_transactions_csv(db, (gen / "transactions.csv").read_bytes())
    run_transaction_analysis(db)
    ingest_logs_stream(db, (gen / "app_logs.jsonl").read_bytes(), "app_logs.jsonl")
    ingest_logs_stream(db, (gen / "app_logs.log").read_bytes(), "app_logs.log")
    ingest_documents_directory(db, docs)


@pytest.mark.unit
def test_validate_cited_doc_ids_strips_ungrounded() -> None:
    valid, stripped = validate_cited_doc_ids(["DOC-003", "DOC-999", "DOC-003"], {"DOC-003", "DOC-004"})
    assert valid == ["DOC-003"]
    assert stripped == 1


@pytest.mark.unit
def test_insufficient_evidence_never_invents_root_cause(temp_db_session: Session) -> None:
    _seed_full_db(temp_db_session)
    report = run_investigation(
        db=temp_db_session,
        request=InvestigationRunRequest(
            query="Why is CORP99999 transaction TX-999999 failing?",
            use_llm=True,
        ),
        llm_provider=MockHallucinatingLLM(),
    )
    assert report.insufficient_evidence is True
    assert report.error_category == "insufficient_evidence"
    assert report.confidence.score == 0.0
    assert report.confidence.label == "LOW"
    assert report.synthesis_mode == "deterministic_fallback"
    assert report.fallback_reason == "skipped_llm_insufficient_evidence"
    assert "Insufficient evidence" in report.probable_root_cause


@pytest.mark.unit
def test_mock_llm_synthesis_strips_hallucinated_citation_and_tracks_approval(
    temp_db_session: Session,
) -> None:
    _seed_full_db(temp_db_session)
    report = run_investigation(
        db=temp_db_session,
        request=InvestigationRunRequest(
            query="Why are transactions associated with CORP102 failing with ERR_LEGAL_ENTITY_MISMATCH?",
            use_llm=True,
            top_k_docs=3,
        ),
        llm_provider=MockHallucinatingLLM(),
    )
    assert report.synthesis_mode == "mock_llm"
    assert report.is_mock is True
    assert report.error_category == "legal_entity_mismatch"
    assert report.ungrounded_citations_stripped == 1
    assert report.tokens_generated == 42
    assert all(d.doc_id != "DOC-999-HALLUCINATED" for d in report.documentation_references)
    assert all(a.execution_mode == "manual_approval_required" for a in report.recommended_corrective_actions)
    assert report.confidence.score > 0.5

    # Human approval trail persists cleanly.
    rec = record_approval_decision(
        db=temp_db_session,
        investigation_id=report.investigation_id,
        payload=ApprovalDecisionRequest(
            decision="approved",
            reviewer="sraya.rajan",
            feedback="Verified routing cache stale; approved manual refresh.",
        ),
    )
    assert rec.decision == "approved"
    assert rec.reviewer == "sraya.rajan"


@pytest.mark.unit
def test_ollama_unavailable_uses_clearly_labelled_deterministic_fallback(
    temp_db_session: Session,
) -> None:
    _seed_full_db(temp_db_session)
    report = run_investigation(
        db=temp_db_session,
        request=InvestigationRunRequest(
            query="Why are transactions for CORP102 failing with ERR_LEGAL_ENTITY_MISMATCH?",
            use_llm=True,
        ),
        llm_provider=UnavailableOllamaMock(),
    )
    assert report.synthesis_mode == "deterministic_fallback"
    assert report.is_mock is False
    assert report.fallback_reason is not None and "ollama_unreachable" in report.fallback_reason
    assert report.error_category == "legal_entity_mismatch"
    assert report.insufficient_evidence is False
    assert len(report.documentation_references) >= 1
