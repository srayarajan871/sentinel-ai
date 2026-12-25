"""Deterministic rule definitions for financial transaction validation."""

from dataclasses import dataclass
from typing import Any

from backend.database.models import Account, CorporateEntity, Transaction


FAILED_STATUSES = frozenset({"FAILED", "ERROR", "TIMEOUT", "REJECTED", "DECLINED"})
REQUIRED_TX_FIELDS = (
    "corporate_id",
    "legal_entity_code",
    "account_id",
    "amount",
    "currency",
    "correlation_id",
    "tx_timestamp",
)
AMOUNT_TOLERANCE = 0.01


@dataclass(frozen=True)
class RuleFinding:
    """Single deterministic rule violation emitted without LLM involvement."""

    tx_id: str
    corporate_id: str | None
    rule_code: str
    category: str
    severity: str
    message: str
    details: dict[str, Any]


def evaluate_transaction(
    tx: Transaction,
    entities: dict[str, CorporateEntity],
    accounts: dict[str, Account],
) -> list[RuleFinding]:
    """Evaluate all deterministic rules against a single transaction record."""
    findings: list[RuleFinding] = []

    # Rule 1: Missing required transaction information
    missing_fields: list[str] = []
    for field_name in REQUIRED_TX_FIELDS:
        val = getattr(tx, field_name)
        if val is None or (isinstance(val, str) and not val.strip()):
            missing_fields.append(field_name)

    if missing_fields:
        findings.append(
            RuleFinding(
                tx_id=tx.tx_id,
                corporate_id=tx.corporate_id,
                rule_code="MISSING_TRANSACTION_INFO",
                category="missing_transaction_details",
                severity="MEDIUM",
                message=f"Transaction missing required fields: {', '.join(missing_fields)}.",
                details={"missing_fields": missing_fields},
            )
        )

    # Rule 2: Invalid corporate ID (unknown or inactive)
    entity = entities.get(tx.corporate_id) if tx.corporate_id else None
    if tx.corporate_id and entity is None:
        findings.append(
            RuleFinding(
                tx_id=tx.tx_id,
                corporate_id=tx.corporate_id,
                rule_code="INVALID_CORPORATE_ID",
                category="invalid_corporate_id",
                severity="HIGH",
                message=f"Corporate ID '{tx.corporate_id}' does not exist in master records.",
                details={"corporate_id": tx.corporate_id, "reason": "not_found"},
            )
        )
    elif entity is not None and entity.status.upper() != "ACTIVE":
        findings.append(
            RuleFinding(
                tx_id=tx.tx_id,
                corporate_id=tx.corporate_id,
                rule_code="INVALID_CORPORATE_ID",
                category="invalid_corporate_id",
                severity="HIGH",
                message=f"Corporate ID '{tx.corporate_id}' is not ACTIVE (status={entity.status}).",
                details={"corporate_id": tx.corporate_id, "reason": "inactive", "status": entity.status},
            )
        )

    # Rule 3: Legal entity mismatch
    if entity is not None and tx.legal_entity_code:
        if tx.legal_entity_code.strip().upper() != entity.legal_entity_code.strip().upper():
            findings.append(
                RuleFinding(
                    tx_id=tx.tx_id,
                    corporate_id=tx.corporate_id,
                    rule_code="LEGAL_ENTITY_MISMATCH",
                    category="legal_entity_mismatch",
                    severity="HIGH",
                    message=(
                        f"Legal entity mismatch for {tx.corporate_id}: "
                        f"received '{tx.legal_entity_code}', expected '{entity.legal_entity_code}'."
                    ),
                    details={
                        "received_legal_entity": tx.legal_entity_code,
                        "expected_legal_entity": entity.legal_entity_code,
                    },
                )
            )

    # Rule 4: Invalid account reference (missing, inactive, or wrong corporate owner)
    account = accounts.get(tx.account_id) if tx.account_id else None
    if tx.account_id and account is None:
        findings.append(
            RuleFinding(
                tx_id=tx.tx_id,
                corporate_id=tx.corporate_id,
                rule_code="INVALID_ACCOUNT_REFERENCE",
                category="invalid_account_reference",
                severity="HIGH",
                message=f"Account '{tx.account_id}' does not exist in master account registry.",
                details={"account_id": tx.account_id, "reason": "not_found"},
            )
        )
    elif account is not None:
        if account.status.upper() != "ACTIVE":
            findings.append(
                RuleFinding(
                    tx_id=tx.tx_id,
                    corporate_id=tx.corporate_id,
                    rule_code="INVALID_ACCOUNT_REFERENCE",
                    category="invalid_account_reference",
                    severity="HIGH",
                    message=f"Account '{tx.account_id}' is not ACTIVE (status={account.status}).",
                    details={"account_id": tx.account_id, "reason": "inactive", "status": account.status},
                )
            )
        if tx.corporate_id and account.corporate_id != tx.corporate_id:
            findings.append(
                RuleFinding(
                    tx_id=tx.tx_id,
                    corporate_id=tx.corporate_id,
                    rule_code="INVALID_ACCOUNT_REFERENCE",
                    category="invalid_account_reference",
                    severity="CRITICAL",
                    message=(
                        f"Account '{tx.account_id}' belongs to '{account.corporate_id}', "
                        f"not '{tx.corporate_id}'."
                    ),
                    details={
                        "account_id": tx.account_id,
                        "reason": "owner_mismatch",
                        "tx_corporate_id": tx.corporate_id,
                        "account_corporate_id": account.corporate_id,
                    },
                )
            )

    # Rule 5: Amount inconsistencies (non-positive, mismatch vs expected_amount, currency mismatch)
    amount_issues: list[dict[str, Any]] = []
    if tx.amount is not None and tx.amount <= 0:
        amount_issues.append({"reason": "non_positive_amount", "amount": tx.amount})
    if (
        tx.amount is not None
        and tx.expected_amount is not None
        and abs(tx.amount - tx.expected_amount) > AMOUNT_TOLERANCE
    ):
        amount_issues.append(
            {
                "reason": "expected_amount_mismatch",
                "amount": tx.amount,
                "expected_amount": tx.expected_amount,
                "difference": round(tx.amount - tx.expected_amount, 4),
            }
        )
    if (
        account is not None
        and tx.currency is not None
        and tx.currency.upper() != account.currency.upper()
    ):
        amount_issues.append(
            {
                "reason": "currency_mismatch",
                "tx_currency": tx.currency,
                "account_currency": account.currency,
            }
        )

    if amount_issues:
        findings.append(
            RuleFinding(
                tx_id=tx.tx_id,
                corporate_id=tx.corporate_id,
                rule_code="AMOUNT_INCONSISTENCY",
                category="amount_mismatch",
                severity="HIGH",
                message=f"Amount/currency inconsistency detected ({len(amount_issues)} issue(s)).",
                details={"issues": amount_issues},
            )
        )

    # Rule 6: Failed downstream processing
    status_upper = (tx.status or "").upper()
    if status_upper in FAILED_STATUSES or (tx.error_code and tx.error_code.strip()):
        severity = "CRITICAL" if status_upper == "TIMEOUT" else "HIGH"
        findings.append(
            RuleFinding(
                tx_id=tx.tx_id,
                corporate_id=tx.corporate_id,
                rule_code="DOWNSTREAM_PROCESSING_FAILURE",
                category="downstream_service_failure",
                severity=severity,
                message=(
                    f"Downstream processing failure (status={status_upper}"
                    f"{f', error_code={tx.error_code}' if tx.error_code else ''}"
                    f"{f', service={tx.downstream_service}' if tx.downstream_service else ''})."
                ),
                details={
                    "status": status_upper,
                    "error_code": tx.error_code,
                    "downstream_service": tx.downstream_service,
                },
            )
        )

    return findings
