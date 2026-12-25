"""Unit tests for JSON and text log parsing, classification, and ID extraction."""

import pytest

from backend.log_engine.parser import parse_log_line


@pytest.mark.unit
def test_parse_structured_json_log_with_aliases() -> None:
    line = (
        '{"ts":"2026-12-01T08:05:12Z","severity":"WARN","component":"ledger-db-gateway",'
        '"log_id":"LOG-00010","corr_id":"CORR-002-001","transaction_id":"TX-000011",'
        '"corp_id":"CORP102","code":"ERR_DB_TIMEOUT","msg":"Query exceeded threshold","host":"node-01"}'
    )
    parsed = parse_log_line(line)
    assert parsed.raw_format == "json"
    assert parsed.level == "WARNING"
    assert parsed.classification == "warning"
    assert parsed.service == "ledger-db-gateway"
    assert parsed.log_ref_id == "LOG-00010"
    assert parsed.correlation_id == "CORR-002-001"
    assert parsed.tx_id == "TX-000011"
    assert parsed.corporate_id == "CORP102"
    assert parsed.error_code == "ERR_DB_TIMEOUT"
    assert parsed.metadata == {"host": "node-01"}


@pytest.mark.unit
def test_parse_bracketed_text_log() -> None:
    line = (
        '2026-12-01T08:01:05+00:00 [FATAL] [entity-validation-service] '
        'log_ref=LOG-00001 corr=CORR-001-001 tx=TX-000001 corp=CORP102 '
        'code=ERR_CORP_NOT_FOUND msg="Corporate ID missing in registry"'
    )
    parsed = parse_log_line(line)
    assert parsed.raw_format == "text"
    assert parsed.level == "CRITICAL"
    assert parsed.classification == "error"
    assert parsed.service == "entity-validation-service"
    assert parsed.log_ref_id == "LOG-00001"
    assert parsed.correlation_id == "CORR-001-001"
    assert parsed.tx_id == "TX-000001"
    assert parsed.corporate_id == "CORP102"
    assert parsed.error_code == "ERR_CORP_NOT_FOUND"
    assert parsed.message == "Corporate ID missing in registry"


@pytest.mark.unit
def test_parse_simple_text_log_extracts_fallback_ids() -> None:
    line = (
        "2026-12-01 09:10:00 ERR payments-api-gateway: "
        "Dispatch failed for TX-000050 (CORR-005-002) CORP104 ERR_UPSTREAM_503"
    )
    parsed = parse_log_line(line)
    assert parsed.raw_format == "text"
    assert parsed.level == "ERROR"
    assert parsed.classification == "error"
    assert parsed.service == "payments-api-gateway"
    assert parsed.tx_id == "TX-000050"
    assert parsed.correlation_id == "CORR-005-002"
    assert parsed.corporate_id == "CORP104"
    assert parsed.error_code == "ERR_UPSTREAM_503"


@pytest.mark.unit
def test_parse_rejects_malformed_lines() -> None:
    with pytest.raises(ValueError):
        parse_log_line("")
    with pytest.raises(ValueError):
        parse_log_line('{"level":"ERROR"}')  # missing message
    with pytest.raises(ValueError):
        parse_log_line('["not","a","dict"]')
    with pytest.raises(ValueError):
        parse_log_line("completely unstructured garbage line")
