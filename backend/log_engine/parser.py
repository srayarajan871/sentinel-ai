"""Lightweight parser and classifier for structured JSON and basic text logs."""

from datetime import datetime, timezone
import hashlib
import json
import re
from typing import Any

from backend.schemas.log import LogClassification, LogLevel, ParsedLogEntry


LEVEL_MAP: dict[str, LogLevel] = {
    "DEBUG": "DEBUG",
    "TRACE": "DEBUG",
    "INFO": "INFO",
    "NOTICE": "INFO",
    "WARN": "WARNING",
    "WARNING": "WARNING",
    "ERROR": "ERROR",
    "ERR": "ERROR",
    "CRITICAL": "CRITICAL",
    "CRIT": "CRITICAL",
    "FATAL": "CRITICAL",
}

CLASSIFICATION_MAP: dict[LogLevel, LogClassification] = {
    "DEBUG": "debug",
    "INFO": "info",
    "WARNING": "warning",
    "ERROR": "error",
    "CRITICAL": "error",
}

# Primary structured text format:
# 2026-12-01T08:00:01+00:00 [ERROR] [entity-validation-service] key=val msg="..."
TEXT_BRACKET_RE = re.compile(
    r"^(?P<ts>\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})?)\s+"
    r"\[(?P<level>[A-Za-z]+)\]\s+"
    r"\[(?P<service>[^\]\s]+)\]\s+"
    r"(?P<rest>.*)$"
)

# Secondary simple text format:
# 2026-12-01 08:00:01 WARN ledger-db-gateway: Message...
TEXT_SIMPLE_RE = re.compile(
    r"^(?P<ts>\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})?)\s+"
    r"(?P<level>DEBUG|TRACE|INFO|NOTICE|WARN|WARNING|ERROR|ERR|CRITICAL|CRIT|FATAL)\s+"
    r"(?P<service>[A-Za-z0-9._-]+)[:\s]+(?P<rest>.*)$",
    re.IGNORECASE,
)

# Key-value pairs in text logs: key=value or key="quoted value"
KV_RE = re.compile(r'([A-Za-z_][A-Za-z0-9_]*)=(?:"([^"]*)"|([^\s]+))')

# Fallback entity/ID extractors for unstructured text messages
CORR_ID_RE = re.compile(r"\b(CORR-[A-Za-z0-9-]+)\b")
TX_ID_RE = re.compile(r"\b(TX-(?:LIVE-[A-Z0-9]+-\d+|\d+))\b")
CORP_ID_RE = re.compile(r"\b(CORP\d+)\b")
LOG_REF_RE = re.compile(r"\b(LOG-\d+)\b")
ERR_CODE_RE = re.compile(r"\b(ERR_[A-Z0-9_]+)\b")
ISO_TS_RE = re.compile(r"(\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})?)")


def compute_dedup_hash(raw_line: str) -> str:
    """Return deterministic SHA-256 hash of a normalized log line."""
    return hashlib.sha256(raw_line.strip().encode("utf-8")).hexdigest()


def normalize_level(raw_level: str | None) -> tuple[LogLevel, LogClassification]:
    """Normalize raw severity string and map to classification bucket."""
    if not raw_level:
        return "INFO", "info"
    normalized = LEVEL_MAP.get(raw_level.strip().upper(), "INFO")
    return normalized, CLASSIFICATION_MAP[normalized]


def parse_timestamp(raw_ts: Any) -> datetime | None:
    """Parse ISO-8601 timestamp string into timezone-aware UTC datetime."""
    if raw_ts is None:
        return None
    text = str(raw_ts).strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    dt = datetime.fromisoformat(text)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def _clean_str(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text if text else None


def _extract_fallback_ids(text: str) -> dict[str, str | None]:
    corr = CORR_ID_RE.search(text)
    tx = TX_ID_RE.search(text)
    corp = CORP_ID_RE.search(text)
    log_ref = LOG_REF_RE.search(text)
    err_code = ERR_CODE_RE.search(text)
    return {
        "correlation_id": corr.group(1) if corr else None,
        "tx_id": tx.group(1) if tx else None,
        "corporate_id": corp.group(1) if corp else None,
        "log_ref_id": log_ref.group(1) if log_ref else None,
        "error_code": err_code.group(1) if err_code else None,
    }


def _parse_json_line(raw_line: str) -> ParsedLogEntry:
    data = json.loads(raw_line)
    if not isinstance(data, dict):
        raise ValueError("JSON log line must be an object.")

    ts = parse_timestamp(data.get("timestamp") or data.get("ts") or data.get("time"))
    raw_level = _clean_str(data.get("level") or data.get("severity"))
    level, classification = normalize_level(raw_level)
    service = _clean_str(data.get("service") or data.get("logger") or data.get("component"))
    message = _clean_str(data.get("message") or data.get("msg"))
    if not message:
        raise ValueError("JSON log object missing required 'message' field.")

    fallbacks = _extract_fallback_ids(message)
    log_ref_id = _clean_str(data.get("log_ref_id") or data.get("log_id")) or fallbacks["log_ref_id"]
    correlation_id = (
        _clean_str(data.get("correlation_id") or data.get("corr_id") or data.get("trace_id"))
        or fallbacks["correlation_id"]
    )
    tx_id = _clean_str(data.get("tx_id") or data.get("transaction_id")) or fallbacks["tx_id"]
    corporate_id = _clean_str(data.get("corporate_id") or data.get("corp_id")) or fallbacks["corporate_id"]
    error_code = _clean_str(data.get("error_code") or data.get("code")) or fallbacks["error_code"]

    known_keys = {
        "timestamp", "ts", "time", "level", "severity", "service", "logger", "component",
        "message", "msg", "log_ref_id", "log_id", "correlation_id", "corr_id", "trace_id",
        "tx_id", "transaction_id", "corporate_id", "corp_id", "error_code", "code",
    }
    metadata: dict[str, Any] = {}
    if isinstance(data.get("metadata"), dict):
        metadata.update(data["metadata"])
    for k, v in data.items():
        if k not in known_keys and k != "metadata":
            metadata[k] = v

    return ParsedLogEntry(
        log_ref_id=log_ref_id,
        dedup_hash=compute_dedup_hash(raw_line),
        log_timestamp=ts,
        level=level,
        classification=classification,
        service=service,
        correlation_id=correlation_id,
        tx_id=tx_id,
        corporate_id=corporate_id,
        error_code=error_code,
        message=message,
        raw_format="json",
        raw_line=raw_line,
        metadata=metadata,
    )


def _parse_text_line(raw_line: str) -> ParsedLogEntry:
    match = TEXT_BRACKET_RE.match(raw_line) or TEXT_SIMPLE_RE.match(raw_line)
    if match:
        ts = parse_timestamp(match.group("ts"))
        level, classification = normalize_level(match.group("level"))
        service = _clean_str(match.group("service"))
        rest = match.group("rest").strip()
    else:
        # Unrecognized text structure must contain at least a timestamp or known severity token.
        ts_match = ISO_TS_RE.search(raw_line)
        lvl_match = re.search(
            r"\b(DEBUG|TRACE|INFO|NOTICE|WARN|WARNING|ERROR|ERR|CRITICAL|CRIT|FATAL)\b",
            raw_line,
        )
        if not ts_match and not lvl_match:
            raise ValueError("Unparseable text log line: missing timestamp and severity level.")
        ts = parse_timestamp(ts_match.group(1)) if ts_match else None
        level, classification = normalize_level(lvl_match.group(1) if lvl_match else None)
        service = None
        rest = raw_line

    kv: dict[str, str] = {}
    for m in KV_RE.finditer(rest):
        kv[m.group(1).lower()] = m.group(2) if m.group(2) is not None else m.group(3)

    fallbacks = _extract_fallback_ids(rest)
    message = _clean_str(kv.get("msg") or kv.get("message"))
    if not message:
        # Strip recognized key=value tokens if remaining text is non-empty; else keep full rest.
        stripped = KV_RE.sub("", rest).strip(" -|:")
        message = stripped if stripped else rest

    log_ref_id = _clean_str(kv.get("log_ref") or kv.get("log_ref_id") or kv.get("log_id")) or fallbacks["log_ref_id"]
    correlation_id = (
        _clean_str(kv.get("corr") or kv.get("correlation_id") or kv.get("corr_id") or kv.get("trace_id"))
        or fallbacks["correlation_id"]
    )
    tx_id = _clean_str(kv.get("tx") or kv.get("tx_id") or kv.get("transaction_id")) or fallbacks["tx_id"]
    corporate_id = _clean_str(kv.get("corp") or kv.get("corporate_id") or kv.get("corp_id")) or fallbacks["corporate_id"]
    error_code = _clean_str(kv.get("code") or kv.get("error_code")) or fallbacks["error_code"]

    reserved_kv = {
        "msg", "message", "log_ref", "log_ref_id", "log_id",
        "corr", "correlation_id", "corr_id", "trace_id",
        "tx", "tx_id", "transaction_id", "corp", "corporate_id", "corp_id",
        "code", "error_code",
    }
    metadata = {k: v for k, v in kv.items() if k not in reserved_kv}

    return ParsedLogEntry(
        log_ref_id=log_ref_id,
        dedup_hash=compute_dedup_hash(raw_line),
        log_timestamp=ts,
        level=level,
        classification=classification,
        service=service,
        correlation_id=correlation_id,
        tx_id=tx_id,
        corporate_id=corporate_id,
        error_code=error_code,
        message=message,
        raw_format="text",
        raw_line=raw_line,
        metadata=metadata,
    )


def parse_log_line(raw_line: str) -> ParsedLogEntry:
    """Parse a single JSON or text log line into a normalized ParsedLogEntry."""
    line = raw_line.strip()
    if not line:
        raise ValueError("Blank log line.")
    if line.startswith("{"):
        return _parse_json_line(line)
    return _parse_text_line(line)
