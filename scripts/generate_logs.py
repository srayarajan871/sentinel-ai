"""Deterministic synthetic log generator aligned to Phase 1 scenario_manifest.json.

Generates exactly N log entries (default 1,000) split across:
  - datasets/generated/app_logs.jsonl (60% structured JSONL logs)
  - datasets/generated/app_logs.log   (40% plain-text structured logs)

Includes all reserved_log_refs from scenario_manifest.json correlated to
transaction IDs, correlation IDs, corporate IDs, services, error codes, and
timestamps from transactions.csv. Does NOT read ground_truth.json.
"""

from __future__ import annotations

import argparse
import csv
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import random
from typing import Any


SCENARIO_MESSAGES: dict[str, list[str]] = {
    "invalid_corporate_id": [
        "Corporate entity lookup returned no active master record",
        "Validation rejected payment batch due to unknown or inactive corporate ID",
        "Onboarding sync table missing referenced corporate entity",
        "Upstream ERP payload carried stale corporate identifier",
        "Retrying corporate directory lookup failed; aborting transaction",
    ],
    "legal_entity_mismatch": [
        "Legal entity code in request header does not match registered corporate entity",
        "Routing policy blocked payment on legal entity mismatch",
        "Cross-region legal entity mapping discrepancy detected",
        "Cached entity routing table returned outdated subsidiary legal entity code",
        "Compliance pre-check halted settlement due to entity mismatch",
    ],
    "duplicate_transactions": [
        "Idempotency key collision detected for incoming transaction ID",
        "Duplicate transaction submission suppressed by idempotency guard",
        "Queue redelivery replayed previously accepted transaction payload",
        "Scheduler overlap detected while ingesting settlement batch",
        "Returning cached status for duplicate tx_id replay",
    ],
    "missing_transaction_details": [
        "Incoming transaction record missing required routing or account fields",
        "Schema check flagged null correlation_id or account_id on payload",
        "Partial payload transformation dropped currency or legal_entity_code",
        "Record queued with incomplete metadata for deterministic review",
        "Webhook payload validation logged incomplete transaction fields",
    ],
    "database_timeout": [
        "Ledger write timed out after 5000ms waiting for row lock",
        "Database connection pool exhausted during reconciliation batch",
        "Query execution exceeded statement timeout on settlement index scan",
        "Primary DB write latency spike caused transaction rollback",
        "Connection retry budget exhausted against ledger-db-gateway",
    ],
    "api_failure": [
        "Partner clearing API returned HTTP 503 Service Unavailable",
        "External FX quote endpoint throttled request with HTTP 429",
        "Gateway caught upstream HTTP 502 bad gateway during settlement dispatch",
        "Circuit breaker half-open probe failed against partner API",
        "Upstream API request failed after maximum retry attempts",
    ],
    "invalid_account_reference": [
        "Target corporate account status is CLOSED; rejecting transfer",
        "Account ownership check failed: account belongs to another corporate ID",
        "Account registry lookup returned NOT_FOUND for virtual settlement account",
        "Treasury rotation invalidated referenced settlement account",
        "Account validation halted payment prior to ledger posting",
    ],
    "amount_mismatch": [
        "Calculated transaction amount diverges from expected batch total",
        "Currency code on transaction conflicts with settlement account currency",
        "FX rounding delta exceeded tolerance threshold of 0.01",
        "Reconciliation check flagged duplicate fee deduction discrepancy",
        "Ledger amount verification failed during pre-settlement check",
    ],
    "authentication_failure": [
        "Bearer token rejected as expired during batch settlement call",
        "OAuth token refresh race detected across worker threads",
        "Client API secret mismatch after credential rotation",
        "JWT nbf/iat validation failed due to suspected clock skew",
        "Unauthorized downstream dispatch aborted with HTTP 401",
    ],
    "downstream_service_failure": [
        "Clearing-house adapter circuit breaker opened after consecutive errors",
        "ISO-20022 serializer rejected non-ASCII characters in remittance field",
        "Settlement cutoff window passed; downstream rejected batch entry",
        "Downstream clearing confirmation returned terminal failure code",
        "Escalating downstream adapter rejection for manual investigation",
    ],
}

BACKGROUND_SERVICES = (
    "payments-api-gateway",
    "ledger-db-gateway",
    "clearing-house-adapter",
    "reconciliation-service",
    "entity-routing-service",
    "auth-token-service",
    "schema-ingest-service",
    "health-monitor",
)

BACKGROUND_INFO_MSGS = (
    "Transaction validated and forwarded to settlement queue",
    "Ledger entry committed successfully",
    "Heartbeat check succeeded",
    "Batch checkpoint persisted",
    "OAuth token cache refreshed cleanly",
    "Reconciliation micro-batch completed with zero drift",
)

BACKGROUND_WARN_MSGS = (
    "Transient latency spike observed on upstream dependency",
    "Retry scheduled after brief network jitter",
    "Connection pool utilization crossed 75 percent threshold",
    "Rate-limit headroom below 20 percent for partner endpoint",
)


def _load_tx_lookup(tx_csv: Path) -> tuple[dict[str, dict[str, str]], list[dict[str, str]]]:
    by_id: dict[str, dict[str, str]] = {}
    healthy: list[dict[str, str]] = []
    with tx_csv.open("r", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            tx_id = row["tx_id"].strip()
            if tx_id not in by_id:
                by_id[tx_id] = row
            if row.get("status", "").upper() == "COMPLETED":
                healthy.append(row)
    return by_id, healthy


def _format_text_log(entry: dict[str, Any]) -> str:
    parts = [
        entry["timestamp"],
        f"[{entry['level']}]",
        f"[{entry['service']}]",
    ]
    if entry.get("log_ref_id"):
        parts.append(f"log_ref={entry['log_ref_id']}")
    if entry.get("correlation_id"):
        parts.append(f"corr={entry['correlation_id']}")
    if entry.get("tx_id"):
        parts.append(f"tx={entry['tx_id']}")
    if entry.get("corporate_id"):
        parts.append(f"corp={entry['corporate_id']}")
    if entry.get("error_code"):
        parts.append(f"code={entry['error_code']}")
    safe_msg = entry["message"].replace('"', "'")
    parts.append(f'msg="{safe_msg}"')
    return " ".join(parts)


def generate_logs(
    dataset_dir: Path,
    seed: int = 42,
    total_logs: int = 1000,
    json_ratio: float = 0.6,
) -> dict[str, Any]:
    """Generate deterministic JSONL + text logs aligned to scenario_manifest.json."""
    rng = random.Random(seed)
    manifest_path = dataset_dir / "scenario_manifest.json"
    tx_csv = dataset_dir / "transactions.csv"

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    tx_lookup, healthy_txs = _load_tx_lookup(tx_csv)

    entries: list[dict[str, Any]] = []
    default_ts = datetime(2026, 12, 1, 8, 0, 0, tzinfo=timezone.utc)

    # 1. Emit every reserved scenario log ref aligned tightly to its scenario.
    for scn in manifest["scenarios"]:
        category = scn["incident_category"]
        service = scn["primary_service"]
        error_code = scn["error_code"]
        corp_id = scn["primary_corporate_id"]
        tx_ids = scn["transaction_ids"]
        corr_ids = scn["correlation_ids"]
        templates = SCENARIO_MESSAGES.get(category, ["Service error recorded"])

        for idx, log_ref in enumerate(scn["reserved_log_refs"]):
            tx_id = tx_ids[idx % len(tx_ids)] if tx_ids else None
            tx_row = tx_lookup.get(tx_id) if tx_id else None
            corr_id = (
                (tx_row.get("correlation_id") or "").strip()
                if tx_row
                else (corr_ids[idx % len(corr_ids)] if corr_ids else None)
            ) or (corr_ids[0] if corr_ids else None)

            raw_ts = (tx_row.get("tx_timestamp") or "").strip() if tx_row else ""
            if raw_ts:
                base_dt = datetime.fromisoformat(raw_ts.replace("Z", "+00:00"))
            else:
                base_dt = default_ts
            log_dt = base_dt + timedelta(seconds=rng.randint(1, 90))

            if idx == len(scn["reserved_log_refs"]) - 1 and category in ("database_timeout", "api_failure"):
                level = "CRITICAL"
            elif idx == 0 and len(scn["reserved_log_refs"]) > 4:
                level = "WARNING"
            else:
                level = "ERROR"

            entries.append(
                {
                    "timestamp": log_dt.isoformat(),
                    "level": level,
                    "service": service,
                    "log_ref_id": log_ref,
                    "correlation_id": corr_id,
                    "tx_id": tx_id,
                    "corporate_id": corp_id,
                    "error_code": error_code,
                    "message": templates[idx % len(templates)],
                    "metadata": {
                        "host": f"node-{(idx % 4) + 1:02d}",
                        "env": "sim-prod",
                    },
                }
            )

    reserved_count = len(entries)
    if total_logs < reserved_count:
        raise ValueError(
            f"total_logs ({total_logs}) must be >= reserved_log_refs ({reserved_count})."
        )

    # 2. Fill remaining entries with realistic operational background logs.
    bg_counter = reserved_count + 1
    while len(entries) < total_logs:
        roll = rng.random()
        if healthy_txs and roll < 0.72:
            tx_row = rng.choice(healthy_txs)
            raw_ts = (tx_row.get("tx_timestamp") or "").strip()
            base_dt = datetime.fromisoformat(raw_ts.replace("Z", "+00:00")) if raw_ts else default_ts
            log_dt = base_dt + timedelta(seconds=rng.randint(1, 30))
            level = "INFO"
            message = rng.choice(BACKGROUND_INFO_MSGS)
            service = tx_row.get("downstream_service") or rng.choice(BACKGROUND_SERVICES)
            corr_id = tx_row.get("correlation_id") or None
            tx_id = tx_row["tx_id"]
            corp_id = tx_row.get("corporate_id") or None
            error_code = None
        else:
            log_dt = default_ts + timedelta(minutes=rng.randint(0, 60 * 24 * 14))
            level = "WARNING" if roll < 0.90 else ("DEBUG" if roll < 0.97 else "INFO")
            message = rng.choice(BACKGROUND_WARN_MSGS if level == "WARNING" else BACKGROUND_INFO_MSGS)
            service = rng.choice(BACKGROUND_SERVICES)
            corr_id = None
            tx_id = None
            corp_id = None
            error_code = "ERR_TRANSIENT_LATENCY" if level == "WARNING" else None

        entry: dict[str, Any] = {
            "timestamp": log_dt.isoformat(),
            "level": level,
            "service": service,
            "log_ref_id": f"LOG-BG-{bg_counter:05d}",
            "message": message,
            "metadata": {"host": f"node-{(bg_counter % 4) + 1:02d}", "env": "sim-prod"},
        }
        if corr_id:
            entry["correlation_id"] = corr_id
        if tx_id:
            entry["tx_id"] = tx_id
        if corp_id:
            entry["corporate_id"] = corp_id
        if error_code:
            entry["error_code"] = error_code

        entries.append(entry)
        bg_counter += 1

    # Shuffle deterministically then split across JSONL (60%) and text log (40%).
    rng.shuffle(entries)
    json_count = int(round(total_logs * json_ratio))
    json_entries = sorted(entries[:json_count], key=lambda e: e["timestamp"])
    text_entries = sorted(entries[json_count:], key=lambda e: e["timestamp"])

    jsonl_path = dataset_dir / "app_logs.jsonl"
    text_path = dataset_dir / "app_logs.log"

    with jsonl_path.open("w", encoding="utf-8", newline="\n") as handle:
        for entry in json_entries:
            handle.write(json.dumps(entry) + "\n")

    with text_path.open("w", encoding="utf-8", newline="\n") as handle:
        for entry in text_entries:
            handle.write(_format_text_log(entry) + "\n")

    return {
        "total_logs": len(entries),
        "reserved_scenario_logs": reserved_count,
        "background_logs": len(entries) - reserved_count,
        "json_log_entries": len(json_entries),
        "text_log_entries": len(text_entries),
        "files": [jsonl_path.name, text_path.name],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate Sentinel AI Phase 2 synthetic log dataset.")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--total-logs", type=int, default=1000)
    parser.add_argument("--json-ratio", type=float, default=0.6)
    parser.add_argument(
        "--dataset-dir",
        type=Path,
        default=Path(__file__).resolve().parent.parent / "datasets" / "generated",
    )
    args = parser.parse_args()
    summary = generate_logs(
        dataset_dir=args.dataset_dir,
        seed=args.seed,
        total_logs=args.total_logs,
        json_ratio=args.json_ratio,
    )
    print(json.dumps({"status": "ok", "seed": args.seed, "summary": summary}, indent=2))


if __name__ == "__main__":
    main()
