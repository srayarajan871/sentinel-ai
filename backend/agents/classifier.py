"""Deterministic root-cause synthesis, transparent confidence scoring, and grounding checks."""

from __future__ import annotations

from collections import Counter

from backend.schemas.investigation import (
    ConfidenceAssessment,
    CorrectiveAction,
    EvidenceOutput,
)


ERROR_CODE_TO_CATEGORY: dict[str, str] = {
    "ERR_CORP_NOT_FOUND": "invalid_corporate_id",
    "ERR_LEGAL_ENTITY_MISMATCH": "legal_entity_mismatch",
    "ERR_DUPLICATE_TX_ID": "duplicate_transactions",
    "ERR_MISSING_REQUIRED_FIELD": "missing_transaction_details",
    "ERR_DB_TIMEOUT": "database_timeout",
    "ERR_UPSTREAM_503": "api_failure",
    "ERR_INVALID_ACCOUNT": "invalid_account_reference",
    "ERR_AMOUNT_MISMATCH": "amount_mismatch",
    "ERR_AUTH_TOKEN_EXPIRED": "authentication_failure",
    "ERR_DOWNSTREAM_REJECT": "downstream_service_failure",
}

CATEGORY_ROOT_CAUSES: dict[str, str] = {
    "invalid_corporate_id": (
        "Transactions reference corporate_id values that are missing from the corporate_entities "
        "master registry or marked INACTIVE, likely due to an onboarding sync gap or stale ERP batch."
    ),
    "legal_entity_mismatch": (
        "Transaction legal_entity_code disagrees with the authoritative legal entity mapped in "
        "corporate_entities, consistent with outdated routing rules or a stale entity cache."
    ),
    "duplicate_transactions": (
        "Duplicate tx_id submissions were intercepted during ingestion/idempotency checks, indicating "
        "aggressive client retries, broker redelivery, or overlapping batch schedulers."
    ),
    "missing_transaction_details": (
        "Transaction records are missing required business fields (such as account_id, correlation_id, "
        "currency, or legal_entity_code), consistent with upstream CSV/webhook schema drift."
    ),
    "database_timeout": (
        "Ledger write/read operations entered TIMEOUT status with ERR_DB_TIMEOUT, indicating connection "
        "pool exhaustion, long-running lock contention, or missing composite index scans."
    ),
    "api_failure": (
        "Upstream partner clearing or FX API calls failed (HTTP 503/502/429), causing transaction "
        "dispatch failures in payments-api-gateway."
    ),
    "invalid_account_reference": (
        "Transactions reference accounts that are missing, CLOSED/inactive, or owned by a different "
        "corporate entity, indicating account rotation drift or cross-corporate misconfiguration."
    ),
    "amount_mismatch": (
        "Transaction amounts or currencies violate reconciliation rules against expected_amount or "
        "registered account currency, consistent with FX rounding drift or duplicate fee deductions."
    ),
    "authentication_failure": (
        "Requests were rejected with ERR_AUTH_TOKEN_EXPIRED (HTTP 401), consistent with stale rotated "
        "API secrets, OAuth token refresh races, or worker clock skew."
    ),
    "downstream_service_failure": (
        "Downstream clearing-house adapter rejected settlement payloads (ERR_DOWNSTREAM_REJECT), "
        "consistent with an open circuit breaker, ISO-20022 validation rejection, or cutoff window miss."
    ),
}

CATEGORY_REMEDIATIONS: dict[str, list[tuple[str, str, str]]] = {
    "invalid_corporate_id": [
        ("Audit corporate master sync", "Verify missing/inactive corporate_id entries against the onboarding sync feed and deactivate stale ERP templates.", "HIGH"),
        ("Revalidate rejected batch", "After master records are confirmed active, request approval before replaying rejected transactions.", "MEDIUM"),
    ],
    "legal_entity_mismatch": [
        ("Refresh routing cache & entity rules", "Flush client entity caches and update gateway routing headers to match authoritative legal_entity_code values.", "HIGH"),
        ("Run canary payment verification", "Validate a single test payment before approving replay of impacted batches.", "MEDIUM"),
    ],
    "duplicate_transactions": [
        ("Preserve canonical records", "Keep the first accepted tx_id intact and never delete idempotency keys manually.", "CRITICAL"),
        ("Fix retry & scheduler guards", "Add idempotent status polling, broker ack timeout tuning, and scheduler file locks.", "HIGH"),
    ],
    "missing_transaction_details": [
        ("Quarantine incomplete payloads", "Hold affected records and patch the upstream CSV/webhook serializer missing required fields.", "HIGH"),
        ("Add CI schema contract checks", "Verify producer exports include all 7 required business fields prior to batch promotion.", "MEDIUM"),
    ],
    "database_timeout": [
        ("Inspect lock waits & pool saturation", "Review ledger-db-gateway lock metrics and stagger long-running reconciliation jobs off peak windows.", "CRITICAL"),
        ("Add composite indexes & jittered retries", "Confirm indexing on settlement/correlation columns and tune retry backoff.", "HIGH"),
    ],
    "api_failure": [
        ("Verify partner status & rate limits", "Check clearing partner health, honor Retry-After headers, and confirm circuit breaker probes.", "HIGH"),
        ("Approve failover routing if needed", "Shift eligible traffic to secondary rails only with runbook sign-off.", "MEDIUM"),
    ],
    "invalid_account_reference": [
        ("Block cross-corporate postings", "Immediately verify account ownership and prevent further dispatch to closed or mismatched accounts.", "CRITICAL"),
        ("Coordinate treasury rotation update", "Update active account mappings across recurring mandates before retrying payments.", "HIGH"),
    ],
    "amount_mismatch": [
        ("Audit FX quote & fee pipeline", "Compare quote snapshots and fee deductions against the 0.01 tolerance rule.", "HIGH"),
        ("Post approved adjustment entries", "Reconcile discrepancies only via finance-reviewed adjustment entries.", "MEDIUM"),
    ],
    "authentication_failure": [
        ("Verify secret propagation & NTP sync", "Check worker secret versions and ensure clock drift stays below 500ms.", "HIGH"),
        ("Serialize OAuth token refresh", "Apply single-flight locking on token refresh to avoid burst expiration races.", "MEDIUM"),
    ],
    "downstream_service_failure": [
        ("Sanitize ISO-20022 payloads", "Strip unsupported characters from remittance descriptors and verify settlement cutoff windows.", "HIGH"),
        ("Coordinate circuit breaker reset", "Wait for human approval before resetting downstream adapter circuit breakers.", "HIGH"),
    ],
}

CATEGORY_ALTERNATIVES: dict[str, list[str]] = {
    "invalid_corporate_id": ["Temporary replication lag between onboarding database and validation read replica."],
    "legal_entity_mismatch": ["Manual override or mislabeled test traffic submitted into the wrong regional endpoint."],
    "duplicate_transactions": ["Two distinct business payments accidentally generated the same client tx_id sequence."],
    "missing_transaction_details": ["Encoding or delimiter error truncated trailing CSV columns during file export."],
    "database_timeout": ["Transient host CPU/IO throttling coincided with batch write spike."],
    "api_failure": ["Intermittent network egress packet loss or TLS handshake failure between gateway and partner."],
    "invalid_account_reference": ["Delayed provisioning job created a race condition for a newly issued virtual account."],
    "amount_mismatch": ["Outdated FX rate table applied during batch currency conversion."],
    "authentication_failure": ["Manual revocation of an active client credential during security audit."],
    "downstream_service_failure": ["Scheduled partner clearing-house maintenance window rejected late-arriving entries."],
}


def determine_primary_category(evidence: EvidenceOutput) -> tuple[str, bool]:
    """Determine incident error category strictly from observed deterministic evidence.

    Prioritizes specific error codes and specific rule categories over the
    generic 'downstream_service_failure' flag.
    """
    if (
        not evidence.transaction_evidence
        and not evidence.log_evidence
        and not evidence.finding_counts_by_rule
    ):
        return "insufficient_evidence", True

    # 1. Check specific error codes from transaction records and correlated logs.
    code_votes: Counter[str] = Counter()
    for tx in evidence.transaction_evidence:
        if tx.error_code and tx.error_code in ERROR_CODE_TO_CATEGORY:
            code_votes[ERROR_CODE_TO_CATEGORY[tx.error_code]] += 2
    for err_code, count in evidence.log_error_code_counts.items():
        if err_code in ERROR_CODE_TO_CATEGORY:
            code_votes[ERROR_CODE_TO_CATEGORY[err_code]] += count

    if code_votes:
        specific_codes = {k: v for k, v in code_votes.items() if k != "downstream_service_failure"}
        if specific_codes:
            return max(specific_codes.items(), key=lambda kv: (kv[1], kv[0]))[0], False
        return "downstream_service_failure", False

    # 2. Fall back to deterministic rule finding categories.
    cat_votes = Counter(evidence.finding_counts_by_category)
    if cat_votes:
        specific_cats = {k: v for k, v in cat_votes.items() if k != "downstream_service_failure"}
        if specific_cats:
            return max(specific_cats.items(), key=lambda kv: (kv[1], kv[0]))[0], False
        return "downstream_service_failure", False

    return "insufficient_evidence", True


def calculate_confidence(evidence: EvidenceOutput, insufficient: bool) -> ConfidenceAssessment:
    """Compute a transparent, documented weighted heuristic confidence score.

    Weights:
      - deterministic_rule_strength: 0.40
      - log_correlation_coverage:    0.35
      - doc_support_score:           0.25
    Explicitly NOT a calibrated probability.
    """
    if insufficient:
        return ConfidenceAssessment(
            score=0.0,
            label="LOW",
            deterministic_rule_strength=0.0,
            log_correlation_coverage=0.0,
            doc_support_score=0.0,
            interpretation=(
                "Heuristic evidence coverage score = 0.00 (insufficient evidence retrieved). "
                "Not a calibrated statistical probability."
            ),
        )

    # Component 1: ratio of sampled transactions backed by rule findings or error codes.
    tx_total = len(evidence.transaction_evidence)
    if tx_total > 0:
        tx_with_signal = sum(
            1 for tx in evidence.transaction_evidence
            if tx.finding_codes or (tx.error_code and tx.error_code.strip())
        )
        rule_strength = min(1.0, tx_with_signal / tx_total)
    elif evidence.finding_counts_by_rule:
        rule_strength = 0.7
    else:
        rule_strength = 0.0

    # Component 2: log correlation coverage across error/warning logs & matched txs.
    if tx_total > 0:
        matched_txs = {l.tx_id for l in evidence.log_evidence if l.tx_id}
        matched_corrs = {l.correlation_id for l in evidence.log_evidence if l.correlation_id}
        covered = sum(
            1 for tx in evidence.transaction_evidence
            if tx.tx_id in matched_txs or (tx.correlation_id and tx.correlation_id in matched_corrs)
        )
        # Boost slightly when correlated error/warning logs exist at the scope level.
        raw_cov = covered / tx_total
        if evidence.total_matching_logs > 0 and raw_cov < 1.0:
            raw_cov = max(raw_cov, min(0.85, len(evidence.log_evidence) / max(1, tx_total)))
        log_cov = min(1.0, raw_cov)
    elif evidence.total_matching_logs > 0:
        log_cov = min(1.0, len(evidence.log_evidence) / 3.0)
    else:
        log_cov = 0.0

    # Component 3: normalized FTS5 score across top retrieved runbook chunks.
    if evidence.doc_evidence:
        top_scores = [d.score for d in evidence.doc_evidence[:3]]
        doc_support = min(1.0, sum(top_scores) / len(top_scores))
    else:
        doc_support = 0.0

    total = round((0.40 * rule_strength) + (0.35 * log_cov) + (0.25 * doc_support), 4)
    label = "HIGH" if total >= 0.70 else ("MEDIUM" if total >= 0.40 else "LOW")
    return ConfidenceAssessment(
        score=total,
        label=label,
        deterministic_rule_strength=round(rule_strength, 4),
        log_correlation_coverage=round(log_cov, 4),
        doc_support_score=round(doc_support, 4),
        interpretation=(
            f"Weighted heuristic coverage score ({label}: {total:.2f}) computed from "
            f"rule strength ({rule_strength:.2f} x 0.40), log coverage ({log_cov:.2f} x 0.35), "
            f"and FTS5 doc support ({doc_support:.2f} x 0.25). Not a calibrated probability."
        ),
    )


def build_corrective_actions(category: str, doc_ids: list[str]) -> list[CorrectiveAction]:
    """Return manual-approval-only corrective recommendations grounded in runbooks."""
    if category == "insufficient_evidence":
        return [
            CorrectiveAction(
                action_id="ACT-001",
                title="Collect additional telemetry",
                description="Verify transaction IDs, ingest missing logs/documents, and re-run investigation.",
                priority="MEDIUM",
                supporting_doc_ids=[],
            )
        ]

    templates = CATEGORY_REMEDIATIONS.get(
        category,
        [("Manual incident triage", "Inspect correlated logs and transaction findings before taking action.", "MEDIUM")],
    )
    return [
        CorrectiveAction(
            action_id=f"ACT-{idx:03d}",
            title=title,
            description=desc,
            priority=priority,  # type: ignore[arg-type]
            execution_mode="manual_approval_required",
            supporting_doc_ids=doc_ids[:2],
        )
        for idx, (title, desc, priority) in enumerate(templates, start=1)
    ]


def validate_cited_doc_ids(cited: list[str], allowed_doc_ids: set[str]) -> tuple[list[str], int]:
    """Strip any cited doc_id that was not actually retrieved by Agent 2."""
    valid: list[str] = []
    stripped = 0
    for doc_id in cited:
        if doc_id in allowed_doc_ids:
            if doc_id not in valid:
                valid.append(doc_id)
        else:
            stripped += 1
    return valid, stripped
