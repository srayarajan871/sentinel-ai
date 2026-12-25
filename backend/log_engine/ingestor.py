"""Streaming log ingestion for JSONL and plain-text application logs."""

from collections import Counter
import io
import json
from typing import BinaryIO, TextIO

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.core.config import get_settings
from backend.database.models import IngestionRun, LogEntry
from backend.log_engine.parser import parse_log_line
from backend.schemas.log import LogIngestionResponse
from backend.schemas.transaction import IngestionErrorSample, IngestionRunRead


def _to_text_stream(file_obj: BinaryIO | TextIO | bytes | str) -> io.TextIOBase:
    if isinstance(file_obj, str):
        return io.StringIO(file_obj)
    if isinstance(file_obj, bytes):
        return io.StringIO(file_obj.decode("utf-8-sig", errors="replace"))
    if isinstance(file_obj, io.TextIOBase):
        return file_obj
    return io.TextIOWrapper(file_obj, encoding="utf-8-sig", errors="replace", newline="")


def _serialize_run(run: IngestionRun) -> IngestionRunRead:
    return IngestionRunRead(
        id=run.id,
        source_type=run.source_type,
        filename=run.filename,
        records_received=run.records_received,
        records_inserted=run.records_inserted,
        records_updated=run.records_updated,
        duplicates_skipped=run.duplicates_skipped,
        malformed_count=run.malformed_count,
        summary=json.loads(run.summary_json or "{}"),
        created_at=run.created_at,
    )


def ingest_logs_stream(
    db: Session,
    file_obj: BinaryIO | TextIO | bytes | str,
    filename: str = "app_logs.jsonl",
) -> LogIngestionResponse:
    """Stream-ingest JSONL or text log lines with dedup and malformed tracking."""
    max_samples = get_settings().max_ingestion_error_samples
    stream = _to_text_stream(file_obj)

    run = IngestionRun(source_type="logs", filename=filename)
    db.add(run)
    db.flush()

    existing_hashes = set(db.scalars(select(LogEntry.dedup_hash)).all())
    existing_refs = {
        ref for ref in db.scalars(select(LogEntry.log_ref_id).where(LogEntry.log_ref_id.is_not(None))).all()
    }
    seen_hashes: set[str] = set()
    seen_refs: set[str] = set()

    received = inserted = duplicates = malformed = 0
    format_counts: Counter[str] = Counter()
    error_samples: list[IngestionErrorSample] = []
    truncated = False
    batch: list[LogEntry] = []
    commit_chunk = 250

    for line_num, raw_line in enumerate(stream, start=1):
        stripped = raw_line.strip()
        if not stripped:
            continue
        received += 1

        try:
            parsed = parse_log_line(stripped)
        except ValueError as exc:
            malformed += 1
            if len(error_samples) < max_samples:
                error_samples.append(IngestionErrorSample(row_number=line_num, reason=str(exc)))
            else:
                truncated = True
            continue

        is_dup_hash = parsed.dedup_hash in seen_hashes or parsed.dedup_hash in existing_hashes
        is_dup_ref = parsed.log_ref_id is not None and (
            parsed.log_ref_id in seen_refs or parsed.log_ref_id in existing_refs
        )
        if is_dup_hash or is_dup_ref:
            duplicates += 1
            continue

        seen_hashes.add(parsed.dedup_hash)
        if parsed.log_ref_id:
            seen_refs.add(parsed.log_ref_id)
        format_counts[parsed.raw_format] += 1

        batch.append(
            LogEntry(
                log_ref_id=parsed.log_ref_id,
                dedup_hash=parsed.dedup_hash,
                log_timestamp=parsed.log_timestamp,
                level=parsed.level,
                classification=parsed.classification,
                service=parsed.service,
                correlation_id=parsed.correlation_id,
                tx_id=parsed.tx_id,
                corporate_id=parsed.corporate_id,
                error_code=parsed.error_code,
                message=parsed.message,
                raw_format=parsed.raw_format,
                raw_line=parsed.raw_line,
                metadata_json=json.dumps(parsed.metadata),
                source_line_number=line_num,
                ingestion_run_id=run.id,
            )
        )
        inserted += 1

        if len(batch) >= commit_chunk:
            db.add_all(batch)
            db.flush()
            batch.clear()

    if batch:
        db.add_all(batch)

    run.records_received = received
    run.records_inserted = inserted
    run.records_updated = 0
    run.duplicates_skipped = duplicates
    run.malformed_count = malformed
    run.summary_json = json.dumps(
        {
            "format_breakdown": dict(sorted(format_counts.items())),
            "error_samples_truncated": truncated,
        }
    )

    db.commit()
    db.refresh(run)

    return LogIngestionResponse(
        ingestion_run=_serialize_run(run),
        format_breakdown=dict(sorted(format_counts.items())),
        error_samples=error_samples,
        error_samples_truncated=truncated,
    )
