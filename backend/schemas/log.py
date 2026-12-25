"""Pydantic schemas for application logs, ingestion summaries, and correlation."""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from backend.schemas.transaction import IngestionErrorSample, IngestionRunRead, TransactionFindingRead, TransactionRead


LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]
LogClassification = Literal["debug", "info", "warning", "error"]
LogFormat = Literal["json", "text"]


class ParsedLogEntry(BaseModel):
    """Normalized log entry produced by the JSON/text parser."""

    log_ref_id: str | None = None
    dedup_hash: str
    log_timestamp: datetime | None = None
    level: LogLevel = "INFO"
    classification: LogClassification = "info"
    service: str | None = None
    correlation_id: str | None = None
    tx_id: str | None = None
    corporate_id: str | None = None
    error_code: str | None = None
    message: str
    raw_format: LogFormat
    raw_line: str
    metadata: dict[str, Any] = Field(default_factory=dict)


class LogEntryRead(BaseModel):
    """Read schema for persisted log records."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    log_ref_id: str | None
    log_timestamp: datetime | None
    level: str
    classification: str
    service: str | None
    correlation_id: str | None
    tx_id: str | None
    corporate_id: str | None
    error_code: str | None
    message: str
    raw_format: str
    metadata: dict[str, Any] = Field(default_factory=dict)
    source_line_number: int | None
    ingestion_run_id: int | None


class LogIngestionResponse(BaseModel):
    """Summary returned after ingesting a JSONL or text log file."""

    ingestion_run: IngestionRunRead
    format_breakdown: dict[str, int] = Field(default_factory=dict)
    error_samples: list[IngestionErrorSample] = Field(default_factory=list)
    error_samples_truncated: bool = False


class LogStatsResponse(BaseModel):
    """Aggregated log statistics across ingested entries."""

    total_logs: int
    by_level: dict[str, int]
    by_classification: dict[str, int]
    by_service: dict[str, int]
    by_error_code: dict[str, int]
    by_format: dict[str, int]


class LogGroupSummary(BaseModel):
    """Grouped related log events sharing a correlation ID."""

    correlation_id: str
    event_count: int
    error_count: int
    warning_count: int
    services: list[str]
    error_codes: list[str]
    tx_ids: list[str]
    corporate_ids: list[str]
    first_seen: datetime | None
    last_seen: datetime | None


class CorrelationMatchSummary(BaseModel):
    """Counts and metadata summarizing a transaction-to-log correlation."""

    total_logs_matched: int
    direct_tx_id_matches: int
    correlation_id_matches: int
    error_count: int
    warning_count: int
    services_involved: list[str]
    error_codes_observed: list[str]
    first_event_at: datetime | None
    last_event_at: datetime | None


class TransactionLogCorrelationResponse(BaseModel):
    """Combined transaction, rule findings, and correlated log timeline."""

    identifier: str
    matched_transactions: list[TransactionRead] = Field(default_factory=list)
    transaction_findings: list[TransactionFindingRead] = Field(default_factory=list)
    correlated_correlation_ids: list[str] = Field(default_factory=list)
    logs: list[LogEntryRead] = Field(default_factory=list)
    summary: CorrelationMatchSummary
