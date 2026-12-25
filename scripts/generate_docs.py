"""Deterministic generator for 20 synthetic technical runbooks (16 TXT + 4 PDF).

Reads scenario_manifest.json to align all 20 reserved DOC-001..DOC-020 IDs with
services, error codes, and incident categories. Never reads ground_truth.json.
Uses a minimal pure-Python PDF 1.4 writer so PDF extraction with pypdf can be
tested end-to-end without extra PDF generation dependencies.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any


DOC_SPECS: list[dict[str, Any]] = [
    {
        "doc_id": "DOC-001",
        "filename": "doc_001_invalid_corporate_id_runbook.txt",
        "title": "Runbook: Invalid Corporate ID & Onboarding Sync Failures",
        "service": "entity-validation-service",
        "category": "invalid_corporate_id",
        "error_code": "ERR_CORP_NOT_FOUND",
        "body": (
            "Scope: entity-validation-service validation failures returning ERR_CORP_NOT_FOUND.\n\n"
            "Symptoms:\n"
            "Incoming payment batches fail pre-settlement validation because the referenced corporate_id "
            "is missing from the corporate_entities master registry or marked INACTIVE.\n\n"
            "Common Root Causes:\n"
            "1. Onboarding sync feed omitted newly provisioned corporate IDs or lagged behind ERP go-live.\n"
            "2. Decommissioned corporate IDs remained active inside scheduled upstream ERP payment batches.\n"
            "3. Prefix drift or manual typos in regional corporate ID mapping tables.\n\n"
            "Investigation Checklist:\n"
            "Verify corporate_id existence and status in corporate_entities. Cross-check ingestion run logs "
            "for sync gaps, and correlate failed tx_ids using correlation_id inside entity-validation-service.\n\n"
            "Remediation Actions:\n"
            "Re-run the corporate master sync feed, deactivate stale ERP templates referencing closed entities, "
            "and require human approval before replaying rejected payment batches."
        ),
    },
    {
        "doc_id": "DOC-002",
        "filename": "doc_002_corporate_registry_decommissioning.txt",
        "title": "SOP: Corporate Entity Lifecycle & Decommissioning Controls",
        "service": "entity-validation-service",
        "category": "invalid_corporate_id",
        "error_code": "ERR_CORP_NOT_FOUND",
        "body": (
            "Purpose: Standard operating procedure for managing inactive and decommissioned corporate entities.\n\n"
            "When a corporate entity transitions from ACTIVE to INACTIVE, entity-validation-service immediately "
            "blocks new payment submissions with ERR_CORP_NOT_FOUND to prevent unauthorized settlement.\n\n"
            "Escalation Guidance:\n"
            "If active clients suddenly receive invalid corporate ID errors, audit the latest lifecycle status "
            "change timestamp and verify whether an unintended deactivation flag was replicated.\n\n"
            "Rollback:\n"
            "Restore corporate status only after compliance sign-off and dual-control approval."
        ),
    },
    {
        "doc_id": "DOC-003",
        "filename": "doc_003_legal_entity_mismatch_runbook.pdf",
        "title": "Runbook: Legal Entity Mismatch & Routing Rejections",
        "service": "entity-routing-service",
        "category": "legal_entity_mismatch",
        "error_code": "ERR_LEGAL_ENTITY_MISMATCH",
        "body": (
            "Scope: entity-routing-service legal entity validation failures (ERR_LEGAL_ENTITY_MISMATCH).\n\n"
            "Symptoms:\n"
            "Transactions carry a valid corporate_id, but legal_entity_code in the transaction payload disagrees "
            "with the authoritative legal_entity_code stored in corporate_entities.\n\n"
            "Common Root Causes:\n"
            "1. Subsidiary merger changed legal entity code while upstream routing rules stayed outdated.\n"
            "2. Regional payment gateway dispatched APAC or US traffic under an EU legal entity header.\n"
            "3. Stale client-side routing cache retained prior legal entity mapping after entity restructuring.\n\n"
            "Investigation Steps:\n"
            "Compare received legal_entity_code against expected master record. Inspect entity-routing-service "
            "logs by correlation_id to identify the upstream gateway rule or cache version.\n\n"
            "Remediation:\n"
            "Refresh client entity cache, patch regional routing header rules, and validate a single canary "
            "transaction before approving batch replay."
        ),
    },
    {
        "doc_id": "DOC-004",
        "filename": "doc_004_merger_entity_mapping_guide.txt",
        "title": "Architecture Guide: Subsidiary Legal Entity Mapping",
        "service": "entity-routing-service",
        "category": "legal_entity_mismatch",
        "error_code": "ERR_LEGAL_ENTITY_MISMATCH",
        "body": (
            "This guide documents authoritative legal entity code mapping across US, EU, GB, IN, and APAC regions.\n\n"
            "Each corporate_id binds to exactly one active legal_entity_code in corporate_entities. "
            "Compliance pre-checks reject any payment where transaction header legal_entity_code diverges.\n\n"
            "Post-Merger Checklist:\n"
            "Update entity-routing-service config, invalidate downstream caches within 15 minutes, "
            "and monitor ERR_LEGAL_ENTITY_MISMATCH error rates for 48 hours after cutover."
        ),
    },
    {
        "doc_id": "DOC-005",
        "filename": "doc_005_duplicate_tx_idempotency_runbook.txt",
        "title": "Runbook: Duplicate Transaction IDs & Idempotency Guard",
        "service": "idempotency-service",
        "category": "duplicate_transactions",
        "error_code": "ERR_DUPLICATE_TX_ID",
        "body": (
            "Scope: idempotency-service duplicate transaction suppression (ERR_DUPLICATE_TX_ID).\n\n"
            "Symptoms:\n"
            "CSV ingestion or API submission reports skipped duplicate tx_id entries and records "
            "DUPLICATE_TRANSACTION_ID findings.\n\n"
            "Common Root Causes:\n"
            "1. Client retry loop re-submitted identical tx_id without polling settlement status.\n"
            "2. Message broker redelivered an accepted batch after consumer acknowledgement timeout.\n"
            "3. Overlapping cron schedulers processed the same nightly settlement file twice.\n\n"
            "Remediation:\n"
            "Keep the canonical first transaction record intact. Never delete idempotency keys manually. "
            "Fix client exponential backoff, increase consumer ack timeout, and add file-lock guards on schedulers."
        ),
    },
    {
        "doc_id": "DOC-006",
        "filename": "doc_006_batch_scheduler_dedup_policy.txt",
        "title": "Policy: Batch Ingestion Deduplication & Replay Safety",
        "service": "idempotency-service",
        "category": "duplicate_transactions",
        "error_code": "ERR_DUPLICATE_TX_ID",
        "body": (
            "Every transaction submitted to Sentinel AI must carry a globally unique tx_id.\n\n"
            "Both intra-batch and cross-batch duplicate submissions are intercepted and logged in "
            "transaction_findings with source='ingestion_dedup' so deterministic re-analysis preserves audit history.\n\n"
            "Safe Replay Procedure:\n"
            "Verify original settlement status first. Only generate new tx_id values for genuinely unexecuted "
            "payments after finance and engineering sign-off."
        ),
    },
    {
        "doc_id": "DOC-007",
        "filename": "doc_007_missing_fields_schema_runbook.txt",
        "title": "Runbook: Missing Required Transaction Fields",
        "service": "schema-ingest-service",
        "category": "missing_transaction_details",
        "error_code": "ERR_MISSING_REQUIRED_FIELD",
        "body": (
            "Scope: schema-ingest-service incomplete records triggering ERR_MISSING_REQUIRED_FIELD.\n\n"
            "Required Business Fields:\n"
            "corporate_id, legal_entity_code, account_id, amount, currency, correlation_id, and tx_timestamp.\n\n"
            "Common Root Causes:\n"
            "1. Upstream CSV export schema v2 dropped correlation_id or account_id columns.\n"
            "2. Webhook payload transformer truncated currency or timestamp on oversized metadata.\n"
            "3. Manual batch replay omitted legal_entity_code.\n\n"
            "Remediation:\n"
            "Quarantine affected records, patch the upstream serializer mapping, and verify schema contract tests "
            "pass before re-ingesting corrected rows."
        ),
    },
    {
        "doc_id": "DOC-008",
        "filename": "doc_008_csv_contract_specification.txt",
        "title": "Spec: Transaction Ingestion CSV Contract v2",
        "service": "schema-ingest-service",
        "category": "missing_transaction_details",
        "error_code": "ERR_MISSING_REQUIRED_FIELD",
        "body": (
            "The CSV ingestion contract distinguishes syntactic corruption from business completeness.\n\n"
            "Unparseable numeric amounts or invalid JSON payloads are rejected at ingestion time into error_samples. "
            "Rows with valid syntax but blank required fields are persisted so MISSING_TRANSACTION_INFO rules "
            "flag them deterministically for incident investigation.\n\n"
            "Best Practice: Run automated schema checks in CI before promoting producer changes."
        ),
    },
    {
        "doc_id": "DOC-009",
        "filename": "doc_009_database_timeout_runbook.pdf",
        "title": "Runbook: Ledger Database Timeouts & Pool Exhaustion",
        "service": "ledger-db-gateway",
        "category": "database_timeout",
        "error_code": "ERR_DB_TIMEOUT",
        "body": (
            "Scope: ledger-db-gateway write and read timeouts (ERR_DB_TIMEOUT).\n\n"
            "Symptoms:\n"
            "Transactions enter TIMEOUT status (CRITICAL severity) after exceeding 5000ms statement timeout.\n\n"
            "Common Root Causes:\n"
            "1. Connection pool exhaustion caused by long-running reconciliation locks on the ledger table.\n"
            "2. Missing composite index on settlement timestamps triggering full table scans.\n"
            "3. Primary database failover event stalling active write transactions.\n\n"
            "Investigation Steps:\n"
            "Check ledger-db-gateway logs for lock-wait duration and pool saturation warnings. Correlate spike "
            "windows with scheduled reconciliation jobs.\n\n"
            "Remediation:\n"
            "Add covering indexes, shorten lock scopes, stagger reconciliation batches off peak hours, and "
            "tune retry backoff with jitter."
        ),
    },
    {
        "doc_id": "DOC-010",
        "filename": "doc_010_ledger_indexing_best_practices.txt",
        "title": "Guide: Ledger Query Tuning & Lock Contention Prevention",
        "service": "ledger-db-gateway",
        "category": "database_timeout",
        "error_code": "ERR_DB_TIMEOUT",
        "body": (
            "Ledger write reliability depends on fast indexed lookups and bounded transaction durations.\n\n"
            "Maintain composite indexes on (corporate_id, status) and (correlation_id, log_timestamp). "
            "Avoid unpaginated SELECT queries during active settlement windows.\n\n"
            "When pool utilization crosses 75 percent warning threshold, throttle non-critical background jobs."
        ),
    },
    {
        "doc_id": "DOC-011",
        "filename": "doc_011_upstream_api_failures_runbook.txt",
        "title": "Runbook: Payments API Gateway 503/502/429 Failures",
        "service": "payments-api-gateway",
        "category": "api_failure",
        "error_code": "ERR_UPSTREAM_503",
        "body": (
            "Scope: payments-api-gateway upstream HTTP failures (ERR_UPSTREAM_503, 502, 429).\n\n"
            "Common Root Causes:\n"
            "1. Partner clearing API returned HTTP 503 during unannounced maintenance.\n"
            "2. External FX quote endpoint rate-limited burst requests with HTTP 429.\n"
            "3. Malformed TLS renegotiation caused intermittent HTTP 502 gateway resets.\n\n"
            "Remediation:\n"
            "Confirm partner status page, apply token-bucket rate limiting and exponential backoff, "
            "and verify circuit breaker half-open recovery probes before draining queued payments."
        ),
    },
    {
        "doc_id": "DOC-012",
        "filename": "doc_012_partner_api_rate_limits.txt",
        "title": "Reference: Partner Clearing API SLA & Circuit Breakers",
        "service": "payments-api-gateway",
        "category": "api_failure",
        "error_code": "ERR_UPSTREAM_503",
        "body": (
            "External clearing partners enforce strict burst limits and scheduled maintenance windows.\n\n"
            "When rate-limit headroom drops below 20 percent, payments-api-gateway emits WARNING telemetry. "
            "Respect Retry-After headers and route eligible traffic through secondary clearing rails only with "
            "approved failover runbook authorization."
        ),
    },
    {
        "doc_id": "DOC-013",
        "filename": "doc_013_invalid_account_reference_runbook.pdf",
        "title": "Runbook: Invalid, Closed & Cross-Corporate Account References",
        "service": "account-registry-service",
        "category": "invalid_account_reference",
        "error_code": "ERR_INVALID_ACCOUNT",
        "body": (
            "Scope: account-registry-service failures returning ERR_INVALID_ACCOUNT.\n\n"
            "Symptoms:\n"
            "Deterministic rules flag INVALID_ACCOUNT_REFERENCE with reasons not_found, inactive, or owner_mismatch "
            "(CRITICAL severity when an account belongs to a different corporate_id).\n\n"
            "Common Root Causes:\n"
            "1. Settlement batch referenced a CLOSED account after treasury account rotation.\n"
            "2. Cross-corporate misconfiguration routed a payment to another entity's account.\n"
            "3. Virtual account ID was submitted before provisioning completed.\n\n"
            "Remediation:\n"
            "Verify active account ownership in the accounts registry, block cross-corporate postings immediately, "
            "and coordinate treasury updates before retrying failed payments."
        ),
    },
    {
        "doc_id": "DOC-014",
        "filename": "doc_014_treasury_account_rotation_sop.txt",
        "title": "SOP: Treasury Account Rotation & Settlement Cutover",
        "service": "account-registry-service",
        "category": "invalid_account_reference",
        "error_code": "ERR_INVALID_ACCOUNT",
        "body": (
            "Before closing an active settlement account, treasury operations must migrate all recurring payment "
            "mandates and confirm zero pending batches reference the old account_id.\n\n"
            "Maintain dual-account overlap for 7 business days and alert engineering on any ERR_INVALID_ACCOUNT "
            "spikes during cutover."
        ),
    },
    {
        "doc_id": "DOC-015",
        "filename": "doc_015_amount_mismatch_runbook.txt",
        "title": "Runbook: Amount Discrepancies & Currency Conflicts",
        "service": "reconciliation-service",
        "category": "amount_mismatch",
        "error_code": "ERR_AMOUNT_MISMATCH",
        "body": (
            "Scope: reconciliation-service discrepancies returning ERR_AMOUNT_MISMATCH.\n\n"
            "Common Root Causes:\n"
            "1. FX rounding delta between quote engine and expected ledger settlement total (> 0.01 tolerance).\n"
            "2. Invoice batch applied duplicate fee deduction lowering amount below expected_amount.\n"
            "3. Transaction currency conflicted with registered settlement account currency.\n\n"
            "Remediation:\n"
            "Audit FX quote snapshot and fee calculation pipeline, enforce currency-match pre-checks against "
            "accounts master data, and reconcile discrepancies via approved adjustment entries only."
        ),
    },
    {
        "doc_id": "DOC-016",
        "filename": "doc_016_fx_rounding_reconciliation_policy.txt",
        "title": "Policy: Multi-Currency FX Rounding & Tolerance Limits",
        "service": "reconciliation-service",
        "category": "amount_mismatch",
        "error_code": "ERR_AMOUNT_MISMATCH",
        "body": (
            "All monetary comparisons enforce a strict tolerance of 0.01 units in the target settlement currency.\n\n"
            "Non-positive transaction amounts and cross-currency mismatches (e.g., GBP payload targeting a USD account) "
            "trigger AMOUNT_INCONSISTENCY findings automatically and halt settlement pending finance review."
        ),
    },
    {
        "doc_id": "DOC-017",
        "filename": "doc_017_auth_token_failures_runbook.txt",
        "title": "Runbook: Authentication Failures & Expired Bearer Tokens",
        "service": "auth-token-service",
        "category": "authentication_failure",
        "error_code": "ERR_AUTH_TOKEN_EXPIRED",
        "body": (
            "Scope: auth-token-service HTTP 401 rejections and ERR_AUTH_TOKEN_EXPIRED errors.\n\n"
            "Common Root Causes:\n"
            "1. Rotated client API secret was not propagated to batch settlement workers.\n"
            "2. OAuth token refresh race condition served expired bearer tokens under burst concurrency.\n"
            "3. Worker node NTP clock skew broke JWT nbf/iat validation windows.\n\n"
            "Remediation:\n"
            "Verify secret propagation version, serialize token refresh with single-flight locking, and confirm "
            "NTP drift across worker nodes stays below 500ms."
        ),
    },
    {
        "doc_id": "DOC-018",
        "filename": "doc_018_secret_rotation_checklist.txt",
        "title": "Checklist: Zero-Downtime API Secret & JWT Rotation",
        "service": "auth-token-service",
        "category": "authentication_failure",
        "error_code": "ERR_AUTH_TOKEN_EXPIRED",
        "body": (
            "Use overlapping dual-key validation during API secret rotations so in-flight batch jobs complete "
            "without triggering ERR_AUTH_TOKEN_EXPIRED rejections.\n\n"
            "Monitor auth-token-service 401 rate for 24 hours after revoking previous key versions."
        ),
    },
    {
        "doc_id": "DOC-019",
        "filename": "doc_019_downstream_clearing_failures.pdf",
        "title": "Runbook: Downstream Clearing-House Rejections & ISO-20022",
        "service": "clearing-house-adapter",
        "category": "downstream_service_failure",
        "error_code": "ERR_DOWNSTREAM_REJECT",
        "body": (
            "Scope: clearing-house-adapter terminal failures (ERR_DOWNSTREAM_REJECT).\n\n"
            "Common Root Causes:\n"
            "1. Adapter circuit breaker opened after consecutive downstream settlement timeouts.\n"
            "2. ISO-20022 XML serializer rejected non-ASCII characters inside remittance descriptors.\n"
            "3. Batch arrived after daily clearing-house settlement cutoff window.\n\n"
            "Remediation:\n"
            "Sanitize remittance strings to ISO-20022 allowed character sets, verify cutoff schedule alignment, "
            "and wait for human approval before resetting circuit breakers or rescheduling next-day settlement."
        ),
    },
    {
        "doc_id": "DOC-020",
        "filename": "doc_020_iso20022_payload_standards.txt",
        "title": "Reference: ISO-20022 Remittance & Cutoff Window Rules",
        "service": "clearing-house-adapter",
        "category": "downstream_service_failure",
        "error_code": "ERR_DOWNSTREAM_REJECT",
        "body": (
            "Downstream clearing rails require ASCII-safe remittance descriptors, valid BIC/account routing metadata, "
            "and submission prior to regional cutoff deadlines.\n\n"
            "Violations surface as ERR_DOWNSTREAM_REJECT with payload metadata downstream_code=ISO20022_REJECT. "
            "Queue rejected entries for next-window resubmission only after data sanitization."
        ),
    },
]


def _escape_pdf_text(line: str) -> str:
    return line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _wrap_text(text: str, width: int = 86) -> list[str]:
    lines: list[str] = []
    for para in text.split("\n"):
        stripped = para.strip()
        if not stripped:
            lines.append("")
            continue
        words = stripped.split()
        current = words[0]
        for word in words[1:]:
            if len(current) + 1 + len(word) <= width:
                current += " " + word
            else:
                lines.append(current)
                current = word
        lines.append(current)
    return lines


def _write_minimal_pdf(path: Path, title: str, body: str) -> None:
    """Create a valid single-page PDF 1.4 containing extractable Helvetica text."""
    lines = [title, ""] + _wrap_text(body, width=86)
    stream_lines = ["BT", "/F1 11 Tf", "50 760 Td", "14 TL"]
    for idx, line in enumerate(lines[:48]):
        escaped = _escape_pdf_text(line)
        if idx == 0:
            stream_lines.append(f"({escaped}) Tj")
        else:
            stream_lines.append(f"T* ({escaped}) Tj")
    stream_lines.append("ET")
    content_bytes = "\n".join(stream_lines).encode("latin-1", errors="replace")

    objects = [
        b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n",
        b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n",
        (
            b"3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            b"/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>\nendobj\n"
        ),
        b"4 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n",
        (
            f"5 0 obj\n<< /Length {len(content_bytes)} >>\nstream\n".encode("ascii")
            + content_bytes
            + b"\nendstream\nendobj\n"
        ),
    ]

    buf = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for obj in objects:
        offsets.append(len(buf))
        buf.extend(obj)

    xref_pos = len(buf)
    buf.extend(f"xref\n0 {len(objects) + 1}\n".encode("ascii"))
    buf.extend(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        buf.extend(f"{off:010d} 00000 n \n".encode("ascii"))

    buf.extend(
        (
            f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\n"
            f"startxref\n{xref_pos}\n%%EOF\n"
        ).encode("ascii")
    )
    path.write_bytes(bytes(buf))


def generate_docs(docs_dir: Path, manifest_path: Path | None = None) -> dict[str, Any]:
    """Write all 20 synthetic technical runbooks (16 TXT + 4 PDF) and catalog.json."""
    docs_dir.mkdir(parents=True, exist_ok=True)
    catalog_entries: list[dict[str, Any]] = []
    txt_count = pdf_count = 0

    for spec in DOC_SPECS:
        out_path = docs_dir / spec["filename"]
        full_text = f"{spec['title']}\nService: {spec['service']}\nError Code: {spec['error_code']}\n\n{spec['body']}"
        if out_path.suffix.lower() == ".pdf":
            _write_minimal_pdf(out_path, spec["title"], spec["body"])
            doc_type = "pdf"
            pdf_count += 1
        else:
            out_path.write_text(full_text + "\n", encoding="utf-8", newline="\n")
            doc_type = "txt"
            txt_count += 1

        catalog_entries.append(
            {
                "doc_id": spec["doc_id"],
                "title": spec["title"],
                "service": spec["service"],
                "doc_type": doc_type,
                "category": spec["category"],
                "error_code": spec["error_code"],
                "filename": spec["filename"],
            }
        )

    # Validate alignment against scenario_manifest.json if provided.
    manifest_ids: set[str] = set()
    if manifest_path and manifest_path.exists():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest_ids = {
            doc_id for scn in manifest["scenarios"] for doc_id in scn["reserved_doc_ids"]
        }
        generated_ids = {e["doc_id"] for e in catalog_entries}
        missing = sorted(manifest_ids - generated_ids)
        if missing:
            raise ValueError(f"Generated docs missing manifest reserved_doc_ids: {missing}")

    catalog = {
        "schema_version": "1.0",
        "total_documents": len(catalog_entries),
        "txt_count": txt_count,
        "pdf_count": pdf_count,
        "documents": catalog_entries,
    }
    (docs_dir / "catalog.json").write_text(json.dumps(catalog, indent=2), encoding="utf-8")
    return {
        "total_documents": len(catalog_entries),
        "txt_count": txt_count,
        "pdf_count": pdf_count,
        "manifest_doc_ids_matched": len(manifest_ids),
    }


def main() -> None:
    root = Path(__file__).resolve().parent.parent
    parser = argparse.ArgumentParser(description="Generate 20 synthetic technical documents for Phase 3 RAG.")
    parser.add_argument("--docs-dir", type=Path, default=root / "datasets" / "documentation")
    parser.add_argument("--manifest", type=Path, default=root / "datasets" / "generated" / "scenario_manifest.json")
    args = parser.parse_args()
    summary = generate_docs(args.docs_dir, args.manifest)
    print(json.dumps({"status": "ok", "summary": summary}, indent=2))


if __name__ == "__main__":
    main()
