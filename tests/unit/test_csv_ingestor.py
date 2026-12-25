"""Unit tests for streaming CSV ingestion, duplicates, and malformed row handling."""

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.database.models import Transaction, TransactionFinding
from backend.ingestion.csv_ingestor import (
    ingest_accounts_csv,
    ingest_corporate_entities_csv,
    ingest_transactions_csv,
)
from backend.transaction_engine.analyzer import run_transaction_analysis


@pytest.mark.unit
def test_csv_ingestion_tracks_duplicates_and_malformed_rows(temp_db_session: Session) -> None:
    entities_csv = (
        "corporate_id,legal_entity_code,legal_entity_name,country,status\n"
        "CORP102,LE-US-02,Meridian Fintech Corp,US,ACTIVE\n"
    )
    accounts_csv = (
        "account_id,corporate_id,currency,status\n"
        "ACC-1001,CORP102,USD,ACTIVE\n"
    )
    tx_csv = (
        "tx_id,corporate_id,legal_entity_code,account_id,amount,expected_amount,currency,status,error_code,correlation_id,downstream_service,tx_timestamp,payload_json\n"
        "TX-1,CORP102,LE-US-02,ACC-1001,100.00,100.00,USD,COMPLETED,,CORR-1,payments-api-gateway,2026-12-01T10:00:00+00:00,{}\n"
        "TX-1,CORP102,LE-US-02,ACC-1001,100.00,100.00,USD,COMPLETED,,CORR-1,payments-api-gateway,2026-12-01T10:00:00+00:00,{}\n"
        "TX-BAD,CORP102,LE-US-02,ACC-1001,abc,100.00,USD,COMPLETED,,CORR-2,payments-api-gateway,2026-12-01T10:01:00+00:00,{}\n"
        "TX-2,CORP102,LE-EU-99,,250.00,200.00,USD,FAILED,ERR_LE,CORR-3,entity-routing-service,2026-12-01T10:02:00+00:00,{}\n"
    )

    ent_res = ingest_corporate_entities_csv(temp_db_session, entities_csv)
    assert ent_res.ingestion_run.records_inserted == 1

    acct_res = ingest_accounts_csv(temp_db_session, accounts_csv)
    assert acct_res.ingestion_run.records_inserted == 1

    tx_res = ingest_transactions_csv(temp_db_session, tx_csv, filename="batch1.csv")
    assert tx_res.ingestion_run.records_received == 4
    assert tx_res.ingestion_run.records_inserted == 2
    assert tx_res.ingestion_run.duplicates_skipped == 1
    assert tx_res.ingestion_run.malformed_count == 1
    assert tx_res.duplicate_findings_recorded == 1
    assert tx_res.error_samples[0].raw_tx_id == "TX-BAD"

    # Second upload duplicates TX-1 against existing DB.
    tx_res2 = ingest_transactions_csv(temp_db_session, tx_csv, filename="batch2.csv")
    assert tx_res2.ingestion_run.records_inserted == 0
    assert tx_res2.ingestion_run.duplicates_skipped == 3  # TX-1 (x2) + TX-2

    # Deterministic re-analysis must preserve ingestion-time duplicate findings.
    summary = run_transaction_analysis(temp_db_session)
    assert summary.transactions_analyzed == 2
    assert summary.preserved_ingestion_findings == 4
    assert summary.by_rule_code["DUPLICATE_TRANSACTION_ID"] == 4
    assert summary.by_rule_code["LEGAL_ENTITY_MISMATCH"] == 1
    assert summary.by_rule_code["MISSING_TRANSACTION_INFO"] == 1
    assert summary.by_rule_code["AMOUNT_INCONSISTENCY"] == 1
    assert summary.by_rule_code["DOWNSTREAM_PROCESSING_FAILURE"] == 1

    stored_txs = temp_db_session.scalars(select(Transaction)).all()
    assert len(stored_txs) == 2

    dup_findings = temp_db_session.scalars(
        select(TransactionFinding).where(TransactionFinding.rule_code == "DUPLICATE_TRANSACTION_ID")
    ).all()
    assert len(dup_findings) == 4


@pytest.mark.unit
def test_csv_ingestion_rejects_missing_required_headers(temp_db_session: Session) -> None:
    with pytest.raises(ValueError, match="Missing required transaction CSV header"):
        ingest_transactions_csv(temp_db_session, "corporate_id,amount\nCORP102,10.0\n")
