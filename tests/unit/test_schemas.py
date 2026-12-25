"""Unit tests for Pydantic schemas."""

import pytest
from pydantic import ValidationError

from backend.schemas.transaction import AccountCreate, CorporateEntityCreate, TransactionCSVRow


@pytest.mark.unit
def test_corporate_entity_schema_normalizes_codes() -> None:
    entity = CorporateEntityCreate(
        corporate_id=" CORP102 ",
        legal_entity_code="LE-US-02",
        legal_entity_name="Meridian Fintech Corp",
        country="us",
        status="active",
    )
    assert entity.corporate_id == "CORP102"
    assert entity.country == "US"
    assert entity.status == "ACTIVE"


@pytest.mark.unit
def test_account_schema_uppercases_currency_and_status() -> None:
    account = AccountCreate(
        account_id="ACC-1001",
        corporate_id="CORP102",
        currency="usd",
        status="closed",
    )
    assert account.currency == "USD"
    assert account.status == "CLOSED"


@pytest.mark.unit
def test_transaction_row_allows_nullable_business_fields() -> None:
    row = TransactionCSVRow(
        tx_id="TX-000001",
        corporate_id="  ",
        legal_entity_code="",
        account_id="",
        amount="",
        currency="",
        status="failed",
        tx_timestamp="",
        payload_json="",
    )
    assert row.tx_id == "TX-000001"
    assert row.corporate_id is None
    assert row.account_id is None
    assert row.amount is None
    assert row.status == "FAILED"
    assert row.payload_json == {}


@pytest.mark.unit
def test_transaction_row_rejects_malformed_amount_and_json() -> None:
    with pytest.raises(ValidationError):
        TransactionCSVRow(tx_id="TX-BAD-1", amount="not-a-number")

    with pytest.raises(ValidationError):
        TransactionCSVRow(tx_id="TX-BAD-2", payload_json='["not-an-object"]')

    with pytest.raises(ValidationError):
        TransactionCSVRow(tx_id="   ", amount="10.0")
