"""Unit tests covering every deterministic transaction validation rule."""

from datetime import datetime, timezone

import pytest

from backend.database.models import Account, CorporateEntity, Transaction
from backend.transaction_engine.rules import evaluate_transaction


def _make_ref_data() -> tuple[dict[str, CorporateEntity], dict[str, Account]]:
    entities = {
        "CORP102": CorporateEntity(
            corporate_id="CORP102",
            legal_entity_code="LE-US-02",
            legal_entity_name="Meridian Fintech Corp",
            country="US",
            status="ACTIVE",
        ),
        "CORP103": CorporateEntity(
            corporate_id="CORP103",
            legal_entity_code="LE-GB-01",
            legal_entity_name="Thames Clearing Ltd",
            country="GB",
            status="ACTIVE",
        ),
        "CORP115": CorporateEntity(
            corporate_id="CORP115",
            legal_entity_code="LE-US-05",
            legal_entity_name="Legacy Holdings Corp",
            country="US",
            status="INACTIVE",
        ),
    }
    accounts = {
        "ACC-1": Account(account_id="ACC-1", corporate_id="CORP102", currency="USD", status="ACTIVE"),
        "ACC-2": Account(account_id="ACC-2", corporate_id="CORP103", currency="GBP", status="ACTIVE"),
        "ACC-CLOSED": Account(account_id="ACC-CLOSED", corporate_id="CORP102", currency="USD", status="CLOSED"),
    }
    return entities, accounts


def _base_tx(**overrides: object) -> Transaction:
    data: dict[str, object] = {
        "tx_id": "TX-001",
        "corporate_id": "CORP102",
        "legal_entity_code": "LE-US-02",
        "account_id": "ACC-1",
        "amount": 500.0,
        "expected_amount": 500.0,
        "currency": "USD",
        "status": "COMPLETED",
        "error_code": None,
        "correlation_id": "CORR-001",
        "downstream_service": "payments-api-gateway",
        "tx_timestamp": datetime(2026, 12, 1, 9, 0, tzinfo=timezone.utc),
    }
    data.update(overrides)
    return Transaction(**data)


@pytest.mark.unit
def test_healthy_transaction_produces_no_findings() -> None:
    entities, accounts = _make_ref_data()
    findings = evaluate_transaction(_base_tx(), entities, accounts)
    assert findings == []


@pytest.mark.unit
def test_invalid_and_inactive_corporate_id() -> None:
    entities, accounts = _make_ref_data()
    missing_corp = evaluate_transaction(_base_tx(corporate_id="CORP999", account_id="ACC-1"), entities, accounts)
    assert any(f.rule_code == "INVALID_CORPORATE_ID" and f.details["reason"] == "not_found" for f in missing_corp)

    inactive_corp = evaluate_transaction(_base_tx(corporate_id="CORP115", legal_entity_code="LE-US-05"), entities, accounts)
    assert any(f.rule_code == "INVALID_CORPORATE_ID" and f.details["reason"] == "inactive" for f in inactive_corp)


@pytest.mark.unit
def test_legal_entity_mismatch() -> None:
    entities, accounts = _make_ref_data()
    findings = evaluate_transaction(_base_tx(legal_entity_code="LE-EU-99"), entities, accounts)
    assert [f.rule_code for f in findings] == ["LEGAL_ENTITY_MISMATCH"]
    assert findings[0].details["expected_legal_entity"] == "LE-US-02"


@pytest.mark.unit
def test_missing_transaction_information() -> None:
    entities, accounts = _make_ref_data()
    findings = evaluate_transaction(_base_tx(account_id=None, correlation_id=None, currency=None), entities, accounts)
    missing = [f for f in findings if f.rule_code == "MISSING_TRANSACTION_INFO"]
    assert len(missing) == 1
    assert set(missing[0].details["missing_fields"]) == {"account_id", "correlation_id", "currency"}


@pytest.mark.unit
def test_invalid_account_references() -> None:
    entities, accounts = _make_ref_data()

    unknown = evaluate_transaction(_base_tx(account_id="ACC-DOES-NOT-EXIST"), entities, accounts)
    assert any(f.rule_code == "INVALID_ACCOUNT_REFERENCE" and f.details["reason"] == "not_found" for f in unknown)

    closed = evaluate_transaction(_base_tx(account_id="ACC-CLOSED"), entities, accounts)
    assert any(f.rule_code == "INVALID_ACCOUNT_REFERENCE" and f.details["reason"] == "inactive" for f in closed)

    wrong_owner = evaluate_transaction(_base_tx(account_id="ACC-2", currency="GBP"), entities, accounts)
    owner_finding = [f for f in wrong_owner if f.rule_code == "INVALID_ACCOUNT_REFERENCE"]
    assert len(owner_finding) == 1
    assert owner_finding[0].details["reason"] == "owner_mismatch"
    assert owner_finding[0].severity == "CRITICAL"


@pytest.mark.unit
def test_amount_and_currency_inconsistencies() -> None:
    entities, accounts = _make_ref_data()
    findings = evaluate_transaction(
        _base_tx(amount=-10.0, expected_amount=50.0, currency="EUR"),
        entities,
        accounts,
    )
    amt = [f for f in findings if f.rule_code == "AMOUNT_INCONSISTENCY"]
    assert len(amt) == 1
    reasons = {item["reason"] for item in amt[0].details["issues"]}
    assert reasons == {"non_positive_amount", "expected_amount_mismatch", "currency_mismatch"}


@pytest.mark.unit
def test_downstream_processing_failure_and_timeout_severity() -> None:
    entities, accounts = _make_ref_data()
    timeout_findings = evaluate_transaction(
        _base_tx(status="TIMEOUT", error_code="ERR_DB_TIMEOUT", downstream_service="ledger-db-gateway"),
        entities,
        accounts,
    )
    assert len(timeout_findings) == 1
    assert timeout_findings[0].rule_code == "DOWNSTREAM_PROCESSING_FAILURE"
    assert timeout_findings[0].severity == "CRITICAL"
