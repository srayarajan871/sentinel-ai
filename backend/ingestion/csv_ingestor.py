"""Streaming CSV ingestion pipelines for reference data and transactions."""

import csv
import io
import json
from typing import BinaryIO, TextIO

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.core.config import get_settings
from backend.database.models import (
    Account,
    CorporateEntity,
    IngestionRun,
    Transaction,
    TransactionFinding,
)
from backend.schemas.transaction import (
    AccountCreate,
    CorporateEntityCreate,
    IngestionErrorSample,
    IngestionRunRead,
    TransactionCSVRow,
    TransactionIngestionResponse,
)


REQUIRED_TX_HEADERS = {"tx_id"}
REQUIRED_ENTITY_HEADERS = {"corporate_id", "legal_entity_code", "legal_entity_name"}
REQUIRED_ACCOUNT_HEADERS = {"account_id", "corporate_id", "currency"}


def _to_text_stream(file_obj: BinaryIO | TextIO | bytes | str) -> io.TextIOBase:
    if isinstance(file_obj, str):
        return io.StringIO(file_obj)
    if isinstance(file_obj, bytes):
        return io.StringIO(file_obj.decode("utf-8-sig"))
    if isinstance(file_obj, io.TextIOBase):
        return file_obj
    return io.TextIOWrapper(file_obj, encoding="utf-8-sig", newline="")


def _normalize_headers(fieldnames: list[str] | None) -> list[str]:
    if not fieldnames:
        return []
    return [name.strip() for name in fieldnames]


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


def ingest_corporate_entities_csv(
    db: Session,
    file_obj: BinaryIO | TextIO | bytes | str,
    filename: str = "corporate_entities.csv",
) -> TransactionIngestionResponse:
    """Upsert corporate entity master records from CSV."""
    max_samples = get_settings().max_ingestion_error_samples
    stream = _to_text_stream(file_obj)
    reader = csv.DictReader(stream)
    headers = set(_normalize_headers(reader.fieldnames))
    if not REQUIRED_ENTITY_HEADERS.issubset(headers):
        missing = sorted(REQUIRED_ENTITY_HEADERS - headers)
        raise ValueError(f"Missing required corporate entity CSV header(s): {', '.join(missing)}")

    existing = {
        e.corporate_id: e for e in db.scalars(select(CorporateEntity)).all()
    }
    received = inserted = updated = malformed = 0
    error_samples: list[IngestionErrorSample] = []
    truncated = False

    for row_num, raw_row in enumerate(reader, start=2):
        received += 1
        clean_row = {k.strip(): v for k, v in raw_row.items() if k is not None}
        try:
            validated = CorporateEntityCreate.model_validate(clean_row)
        except ValidationError as exc:
            malformed += 1
            if len(error_samples) < max_samples:
                error_samples.append(
                    IngestionErrorSample(row_number=row_num, reason=exc.errors()[0]["msg"])
                )
            else:
                truncated = True
            continue

        if validated.corporate_id in existing:
            record = existing[validated.corporate_id]
            record.legal_entity_code = validated.legal_entity_code
            record.legal_entity_name = validated.legal_entity_name
            record.country = validated.country
            record.status = validated.status
            updated += 1
        else:
            record = CorporateEntity(**validated.model_dump())
            db.add(record)
            existing[validated.corporate_id] = record
            inserted += 1

    run = IngestionRun(
        source_type="corporate_entities",
        filename=filename,
        records_received=received,
        records_inserted=inserted,
        records_updated=updated,
        duplicates_skipped=0,
        malformed_count=malformed,
        summary_json=json.dumps({"error_samples_truncated": truncated}),
    )
    db.add(run)
    db.commit()
    db.refresh(run)

    return TransactionIngestionResponse(
        ingestion_run=_serialize_run(run),
        error_samples=error_samples,
        error_samples_truncated=truncated,
        duplicate_findings_recorded=0,
    )


def ingest_accounts_csv(
    db: Session,
    file_obj: BinaryIO | TextIO | bytes | str,
    filename: str = "accounts.csv",
) -> TransactionIngestionResponse:
    """Upsert corporate account master records from CSV."""
    max_samples = get_settings().max_ingestion_error_samples
    stream = _to_text_stream(file_obj)
    reader = csv.DictReader(stream)
    headers = set(_normalize_headers(reader.fieldnames))
    if not REQUIRED_ACCOUNT_HEADERS.issubset(headers):
        missing = sorted(REQUIRED_ACCOUNT_HEADERS - headers)
        raise ValueError(f"Missing required account CSV header(s): {', '.join(missing)}")

    known_corps = set(db.scalars(select(CorporateEntity.corporate_id)).all())
    existing = {a.account_id: a for a in db.scalars(select(Account)).all()}
    received = inserted = updated = malformed = 0
    error_samples: list[IngestionErrorSample] = []
    truncated = False

    for row_num, raw_row in enumerate(reader, start=2):
        received += 1
        clean_row = {k.strip(): v for k, v in raw_row.items() if k is not None}
        try:
            validated = AccountCreate.model_validate(clean_row)
            if validated.corporate_id not in known_corps:
                raise ValueError(f"Unknown corporate_id '{validated.corporate_id}' in accounts CSV")
        except (ValidationError, ValueError) as exc:
            malformed += 1
            reason = exc.errors()[0]["msg"] if isinstance(exc, ValidationError) else str(exc)
            if len(error_samples) < max_samples:
                error_samples.append(IngestionErrorSample(row_number=row_num, reason=reason))
            else:
                truncated = True
            continue

        if validated.account_id in existing:
            record = existing[validated.account_id]
            record.corporate_id = validated.corporate_id
            record.currency = validated.currency
            record.status = validated.status
            updated += 1
        else:
            record = Account(**validated.model_dump())
            db.add(record)
            existing[validated.account_id] = record
            inserted += 1

    run = IngestionRun(
        source_type="accounts",
        filename=filename,
        records_received=received,
        records_inserted=inserted,
        records_updated=updated,
        duplicates_skipped=0,
        malformed_count=malformed,
        summary_json=json.dumps({"error_samples_truncated": truncated}),
    )
    db.add(run)
    db.commit()
    db.refresh(run)

    return TransactionIngestionResponse(
        ingestion_run=_serialize_run(run),
        error_samples=error_samples,
        error_samples_truncated=truncated,
        duplicate_findings_recorded=0,
    )


def ingest_transactions_csv(
    db: Session,
    file_obj: BinaryIO | TextIO | bytes | str,
    filename: str = "transactions.csv",
) -> TransactionIngestionResponse:
    """Stream-ingest transaction CSV rows, tracking malformed rows and duplicate tx_ids."""
    max_samples = get_settings().max_ingestion_error_samples
    stream = _to_text_stream(file_obj)
    reader = csv.DictReader(stream)
    headers = set(_normalize_headers(reader.fieldnames))
    if not REQUIRED_TX_HEADERS.issubset(headers):
        missing = sorted(REQUIRED_TX_HEADERS - headers)
        raise ValueError(f"Missing required transaction CSV header(s): {', '.join(missing)}")

    run = IngestionRun(
        source_type="transactions",
        filename=filename,
    )
    db.add(run)
    db.flush()  # Assign run.id before referencing from rows/findings.

    existing_tx_ids = {
        row[0]: row[1]
        for row in db.execute(select(Transaction.tx_id, Transaction.corporate_id)).all()
    }
    seen_in_file: dict[str, str | None] = {}

    received = inserted = duplicates = malformed = dup_findings = 0
    error_samples: list[IngestionErrorSample] = []
    truncated = False
    batch: list[Transaction] = []
    findings_batch: list[TransactionFinding] = []
    commit_chunk = 250

    for row_num, raw_row in enumerate(reader, start=2):
        received += 1
        clean_row = {k.strip(): v for k, v in raw_row.items() if k is not None}
        raw_tx_id = str(clean_row.get("tx_id") or "").strip() or None

        try:
            validated = TransactionCSVRow.model_validate(clean_row)
        except (ValidationError, ValueError) as exc:
            malformed += 1
            reason = exc.errors()[0]["msg"] if isinstance(exc, ValidationError) else str(exc)
            if len(error_samples) < max_samples:
                error_samples.append(
                    IngestionErrorSample(row_number=row_num, reason=reason, raw_tx_id=raw_tx_id)
                )
            else:
                truncated = True
            continue

        # Detect duplicates both inside the current file and against persisted DB records.
        if validated.tx_id in seen_in_file or validated.tx_id in existing_tx_ids:
            duplicates += 1
            duplicate_origin = "within_batch" if validated.tx_id in seen_in_file else "existing_db"
            corp_ref = (
                validated.corporate_id
                or seen_in_file.get(validated.tx_id)
                or existing_tx_ids.get(validated.tx_id)
            )
            findings_batch.append(
                TransactionFinding(
                    tx_id=validated.tx_id,
                    corporate_id=corp_ref,
                    rule_code="DUPLICATE_TRANSACTION_ID",
                    category="duplicate_transactions",
                    severity="HIGH",
                    message=(
                        f"Duplicate transaction ID '{validated.tx_id}' detected "
                        f"({duplicate_origin}, row {row_num})."
                    ),
                    details_json=json.dumps(
                        {
                            "duplicate_origin": duplicate_origin,
                            "source_row_number": row_num,
                            "filename": filename,
                        }
                    ),
                    source="ingestion_dedup",
                    ingestion_run_id=run.id,
                )
            )
            dup_findings += 1
            continue

        seen_in_file[validated.tx_id] = validated.corporate_id
        batch.append(
            Transaction(
                tx_id=validated.tx_id,
                corporate_id=validated.corporate_id,
                legal_entity_code=validated.legal_entity_code,
                account_id=validated.account_id,
                amount=validated.amount,
                expected_amount=validated.expected_amount,
                currency=validated.currency,
                status=validated.status,
                error_code=validated.error_code,
                correlation_id=validated.correlation_id,
                downstream_service=validated.downstream_service,
                tx_timestamp=validated.tx_timestamp,
                payload_json=json.dumps(validated.payload_json),
                source_row_number=row_num,
                ingestion_run_id=run.id,
            )
        )
        inserted += 1

        if len(batch) >= commit_chunk:
            db.add_all(batch)
            db.flush()
            batch.clear()
        if len(findings_batch) >= commit_chunk:
            db.add_all(findings_batch)
            db.flush()
            findings_batch.clear()

    if batch:
        db.add_all(batch)
    if findings_batch:
        db.add_all(findings_batch)

    run.records_received = received
    run.records_inserted = inserted
    run.records_updated = 0
    run.duplicates_skipped = duplicates
    run.malformed_count = malformed
    run.summary_json = json.dumps(
        {
            "error_samples_truncated": truncated,
            "duplicate_findings_recorded": dup_findings,
        }
    )

    db.commit()
    db.refresh(run)

    return TransactionIngestionResponse(
        ingestion_run=_serialize_run(run),
        error_samples=error_samples,
        error_samples_truncated=truncated,
        duplicate_findings_recorded=dup_findings,
    )
