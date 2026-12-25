"""Pydantic schemas for reference data, transactions, ingestion, and findings."""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


def _clean_optional_str(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text if text else None


class CorporateEntityCreate(BaseModel):
    """Schema for a corporate entity CSV row."""

    corporate_id: str = Field(min_length=1, max_length=64)
    legal_entity_code: str = Field(min_length=1, max_length=64)
    legal_entity_name: str = Field(min_length=1, max_length=255)
    country: str = Field(default="US", min_length=2, max_length=8)
    status: str = Field(default="ACTIVE", min_length=1, max_length=32)

    @field_validator("corporate_id", "legal_entity_code", "legal_entity_name", "country", "status", mode="before")
    @classmethod
    def strip_text(cls, value: Any) -> Any:
        return str(value).strip() if value is not None else value

    @field_validator("status", "country")
    @classmethod
    def uppercase_codes(cls, value: str) -> str:
        return value.upper()


class AccountCreate(BaseModel):
    """Schema for a corporate account CSV row."""

    account_id: str = Field(min_length=1, max_length=64)
    corporate_id: str = Field(min_length=1, max_length=64)
    currency: str = Field(min_length=3, max_length=8)
    status: str = Field(default="ACTIVE", min_length=1, max_length=32)

    @field_validator("account_id", "corporate_id", "currency", "status", mode="before")
    @classmethod
    def strip_text(cls, value: Any) -> Any:
        return str(value).strip() if value is not None else value

    @field_validator("currency", "status")
    @classmethod
    def uppercase_codes(cls, value: str) -> str:
        return value.upper()


class TransactionCSVRow(BaseModel):
    """Schema validating CSV syntax while keeping business gaps nullable for rule detection."""

    tx_id: str = Field(min_length=1, max_length=64)
    corporate_id: str | None = Field(default=None, max_length=64)
    legal_entity_code: str | None = Field(default=None, max_length=64)
    account_id: str | None = Field(default=None, max_length=64)
    amount: float | None = None
    expected_amount: float | None = None
    currency: str | None = Field(default=None, max_length=8)
    status: str = Field(default="PENDING", min_length=1, max_length=32)
    error_code: str | None = Field(default=None, max_length=64)
    correlation_id: str | None = Field(default=None, max_length=64)
    downstream_service: str | None = Field(default=None, max_length=64)
    tx_timestamp: datetime | None = None
    payload_json: dict[str, Any] = Field(default_factory=dict)

    @field_validator(
        "corporate_id",
        "legal_entity_code",
        "account_id",
        "currency",
        "error_code",
        "correlation_id",
        "downstream_service",
        mode="before",
    )
    @classmethod
    def normalize_optional_str(cls, value: Any) -> str | None:
        return _clean_optional_str(value)

    @field_validator("tx_id", "status", mode="before")
    @classmethod
    def normalize_required_str(cls, value: Any) -> Any:
        if value is None:
            raise ValueError("Field is required")
        cleaned = str(value).strip()
        if not cleaned:
            raise ValueError("Field must not be blank")
        return cleaned

    @field_validator("status")
    @classmethod
    def uppercase_status(cls, value: str) -> str:
        return value.upper()

    @field_validator("currency")
    @classmethod
    def uppercase_currency(cls, value: str | None) -> str | None:
        return value.upper() if value else None

    @field_validator("amount", "expected_amount", mode="before")
    @classmethod
    def parse_optional_float(cls, value: Any) -> float | None:
        cleaned = _clean_optional_str(value)
        if cleaned is None:
            return None
        parsed = float(cleaned)
        return parsed

    @field_validator("tx_timestamp", mode="before")
    @classmethod
    def parse_optional_datetime(cls, value: Any) -> datetime | str | None:
        cleaned = _clean_optional_str(value)
        if cleaned is None:
            return None
        if cleaned.endswith("Z"):
            cleaned = cleaned[:-1] + "+00:00"
        return datetime.fromisoformat(cleaned)

    @field_validator("payload_json", mode="before")
    @classmethod
    def parse_payload_json(cls, value: Any) -> dict[str, Any]:
        import json

        if value is None:
            return {}
        if isinstance(value, dict):
            return value
        cleaned = str(value).strip()
        if not cleaned:
            return {}
        parsed = json.loads(cleaned)
        if not isinstance(parsed, dict):
            raise ValueError("payload_json must be a JSON object")
        return parsed


class TransactionFindingRead(BaseModel):
    """Read schema for deterministic transaction findings."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    tx_id: str
    corporate_id: str | None
    rule_code: str
    category: str
    severity: Literal["LOW", "MEDIUM", "HIGH", "CRITICAL"]
    message: str
    details: dict[str, Any] = Field(default_factory=dict)
    source: str
    ingestion_run_id: int | None
    detected_at: datetime


class TransactionRead(BaseModel):
    """Read schema for transaction listing."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    tx_id: str
    corporate_id: str | None
    legal_entity_code: str | None
    account_id: str | None
    amount: float | None
    expected_amount: float | None
    currency: str | None
    status: str
    error_code: str | None
    correlation_id: str | None
    downstream_service: str | None
    tx_timestamp: datetime | None
    source_row_number: int | None
    ingestion_run_id: int | None


class TransactionDetail(TransactionRead):
    """Detailed transaction view including payload and rule findings."""

    payload: dict[str, Any] = Field(default_factory=dict)
    findings: list[TransactionFindingRead] = Field(default_factory=list)


class IngestionErrorSample(BaseModel):
    """Bounded sample describing a rejected malformed row."""

    row_number: int
    reason: str
    raw_tx_id: str | None = None


class IngestionRunRead(BaseModel):
    """Read schema for persisted ingestion run audit rows."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    source_type: str
    filename: str
    records_received: int
    records_inserted: int
    records_updated: int
    duplicates_skipped: int
    malformed_count: int
    summary: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime


class TransactionIngestionResponse(BaseModel):
    """Summary returned after ingesting a CSV batch."""

    ingestion_run: IngestionRunRead
    error_samples: list[IngestionErrorSample] = Field(default_factory=list)
    error_samples_truncated: bool = False
    duplicate_findings_recorded: int = 0


class TransactionAnalysisRequest(BaseModel):
    """Optional scoping filters when running deterministic analysis."""

    corporate_id: str | None = None
    tx_ids: list[str] | None = None


class TransactionAnalysisSummary(BaseModel):
    """Aggregated result of deterministic transaction validation."""

    transactions_analyzed: int
    transactions_with_findings: int
    total_findings: int
    rule_engine_findings: int
    preserved_ingestion_findings: int
    by_rule_code: dict[str, int]
    by_category: dict[str, int]
    by_severity: dict[str, int]
    duration_ms: float
