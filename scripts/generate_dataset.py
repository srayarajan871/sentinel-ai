"""Deterministic synthetic dataset generator for Sentinel AI (Phase 1).

Generates:
  - datasets/generated/corporate_entities.csv
  - datasets/generated/accounts.csv
  - datasets/generated/transactions.csv (exactly N rows, default 2,000)
  - datasets/generated/scenario_manifest.json (shared 30-scenario contract for Phases 1-3)
  - datasets/generated/ground_truth.json (strictly isolated from DB & investigation pipeline)

Log entries and technical documentation files are generated incrementally in
Phases 2 and 3 using scenario_manifest.json so all IDs align cleanly.
"""

from __future__ import annotations

import argparse
import csv
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import random
from typing import Any


SCENARIO_TEMPLATES: list[dict[str, Any]] = [
    {
        "category": "invalid_corporate_id",
        "service": "entity-validation-service",
        "error_code": "ERR_CORP_NOT_FOUND",
        "doc_ids": ["DOC-001", "DOC-002"],
        "root_causes": [
            "Corporate ID omitted from onboarding sync feed leaving unregistered references.",
            "Decommissioned corporate ID still active in upstream ERP payment batch job.",
            "Typo/prefix drift in corporate ID mapping table after regional migration.",
        ],
    },
    {
        "category": "legal_entity_mismatch",
        "service": "entity-routing-service",
        "error_code": "ERR_LEGAL_ENTITY_MISMATCH",
        "doc_ids": ["DOC-003", "DOC-004"],
        "root_causes": [
            "Corporate entity mapped to outdated subsidiary legal entity code following merger.",
            "Payment gateway routing rule sent APAC entity traffic under EU legal entity header.",
            "Stale Redis-like local cache in client adapter retained prior legal entity code.",
        ],
    },
    {
        "category": "duplicate_transactions",
        "service": "idempotency-service",
        "error_code": "ERR_DUPLICATE_TX_ID",
        "doc_ids": ["DOC-005", "DOC-006"],
        "root_causes": [
            "Client retry policy re-submitted identical tx_id without checking idempotency status.",
            "Message queue redelivery triggered duplicate batch dispatch after consumer ack timeout.",
            "Upstream scheduler overlap executed the same nightly settlement file twice.",
        ],
    },
    {
        "category": "missing_transaction_details",
        "service": "schema-ingest-service",
        "error_code": "ERR_MISSING_REQUIRED_FIELD",
        "doc_ids": ["DOC-007", "DOC-008"],
        "root_causes": [
            "Upstream CSV export dropped correlation_id and account_id columns on schema v2 rollout.",
            "Partial payload truncation in webhook transformer removed currency and timestamp fields.",
            "Legacy batch client omitted legal_entity_code during manual replay.",
        ],
    },
    {
        "category": "database_timeout",
        "service": "ledger-db-gateway",
        "error_code": "ERR_DB_TIMEOUT",
        "doc_ids": ["DOC-009", "DOC-010"],
        "root_causes": [
            "Connection pool exhaustion caused by long-running reconciliation lock on ledger table.",
            "Missing composite index on settlement timestamp triggered full table scan timeouts.",
            "Primary DB failover spike stalled write transactions past the 5s client timeout.",
        ],
    },
    {
        "category": "api_failure",
        "service": "payments-api-gateway",
        "error_code": "ERR_UPSTREAM_503",
        "doc_ids": ["DOC-011", "DOC-012"],
        "root_causes": [
            "Partner clearing API returned HTTP 503 during unannounced maintenance window.",
            "Rate-limit throttling (HTTP 429) on external FX quote endpoint dropped batch payments.",
            "Malformed TLS renegotiation caused intermittent gateway 502 resets.",
        ],
    },
    {
        "category": "invalid_account_reference",
        "service": "account-registry-service",
        "error_code": "ERR_INVALID_ACCOUNT",
        "doc_ids": ["DOC-013", "DOC-014"],
        "root_causes": [
            "Transactions referenced closed corporate settlement account after treasury rotation.",
            "Cross-corporate account misconfiguration routed payment to another entity's account.",
            "Unregistered virtual account identifier passed before account provisioning completed.",
        ],
    },
    {
        "category": "amount_mismatch",
        "service": "reconciliation-service",
        "error_code": "ERR_AMOUNT_MISMATCH",
        "doc_ids": ["DOC-015", "DOC-016"],
        "root_causes": [
            "Currency rounding discrepancy between FX engine and ledger expected amount.",
            "Invoice batch applied duplicate fee deduction producing mismatch vs expected total.",
            "Transaction currency code conflicted with target settlement account currency.",
        ],
    },
    {
        "category": "authentication_failure",
        "service": "auth-token-service",
        "error_code": "ERR_AUTH_TOKEN_EXPIRED",
        "doc_ids": ["DOC-017", "DOC-018"],
        "root_causes": [
            "Rotated client API secret was not propagated to batch settlement worker.",
            "OAuth token refresh race condition produced expired bearer tokens under burst load.",
            "Clock skew on worker node caused JWT nbf/iat validation rejection.",
        ],
    },
    {
        "category": "downstream_service_failure",
        "service": "clearing-house-adapter",
        "error_code": "ERR_DOWNSTREAM_REJECT",
        "doc_ids": ["DOC-019", "DOC-020"],
        "root_causes": [
            "Clearing-house adapter circuit breaker opened after consecutive downstream failures.",
            "ISO-20022 payload serializer rejected non-ASCII remittance descriptor.",
            "Settlement cutoff window violation caused downstream batch rejection.",
        ],
    },
]

CORPORATE_ENTITIES = [
    ("CORP101", "LE-US-01", "Northstar Payments Inc", "US", "ACTIVE"),
    ("CORP102", "LE-US-02", "Meridian Fintech Corp", "US", "ACTIVE"),
    ("CORP103", "LE-GB-01", "Thames Clearing Ltd", "GB", "ACTIVE"),
    ("CORP104", "LE-EU-01", "Alpen Capital GmbH", "DE", "ACTIVE"),
    ("CORP105", "LE-IN-01", "Deccan Treasury Pvt Ltd", "IN", "ACTIVE"),
    ("CORP106", "LE-SG-01", "Straits Commerce Pte", "SG", "ACTIVE"),
    ("CORP107", "LE-US-03", "Harborline Logistics LLC", "US", "ACTIVE"),
    ("CORP108", "LE-GB-02", "Camden Retail Holdings", "GB", "ACTIVE"),
    ("CORP109", "LE-EU-02", "Nordic Freight AB", "SE", "ACTIVE"),
    ("CORP110", "LE-IN-02", "Indus SaaS Systems", "IN", "ACTIVE"),
    ("CORP111", "LE-US-04", "Summit Health Billing", "US", "ACTIVE"),
    ("CORP112", "LE-AU-01", "Pacific Energy Pty", "AU", "ACTIVE"),
    ("CORP113", "LE-CA-01", "Maple Cloud Corp", "CA", "ACTIVE"),
    ("CORP114", "LE-EU-03", "Iberia Trade SA", "ES", "ACTIVE"),
    ("CORP115", "LE-US-05", "Legacy Holdings Corp", "US", "INACTIVE"),
]

CURRENCIES = ("USD", "EUR", "GBP", "INR")
SERVICES = (
    "payments-api-gateway",
    "ledger-db-gateway",
    "clearing-house-adapter",
    "reconciliation-service",
    "entity-routing-service",
)


def _write_csv(path: Path, fieldnames: list[str], rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def generate_dataset(
    output_dir: Path,
    seed: int = 42,
    total_transactions: int = 2000,
    scenario_count: int = 30,
) -> dict[str, Any]:
    """Generate deterministic Phase 1 reference CSVs, transactions, manifest, and isolated ground truth."""
    rng = random.Random(seed)
    output_dir.mkdir(parents=True, exist_ok=True)

    # 1. Corporate entities
    entity_rows = [
        {
            "corporate_id": cid,
            "legal_entity_code": le,
            "legal_entity_name": name,
            "country": country,
            "status": status,
        }
        for cid, le, name, country, status in CORPORATE_ENTITIES
    ]
    entity_map = {r["corporate_id"]: r for r in entity_rows}

    # 2. Corporate accounts (3 per corporate = 45 accounts)
    account_rows: list[dict[str, Any]] = []
    accounts_by_corp: dict[str, list[dict[str, Any]]] = {}
    acct_seq = 1001
    for ent in entity_rows:
        cid = ent["corporate_id"]
        accounts_by_corp[cid] = []
        for idx in range(3):
            currency = CURRENCIES[idx % len(CURRENCIES)]
            if cid == "CORP102" and idx == 0:
                currency = "USD"
            acct_status = "CLOSED" if (cid == "CORP114" and idx == 2) else "ACTIVE"
            row = {
                "account_id": f"ACC-{acct_seq}",
                "corporate_id": cid,
                "currency": currency,
                "status": acct_status,
            }
            acct_seq += 1
            account_rows.append(row)
            accounts_by_corp[cid].append(row)

    active_corps = [r["corporate_id"] for r in entity_rows if r["status"] == "ACTIVE"]

    # 3. Build shared 30-scenario definitions (3 per category).
    base_time = datetime(2026, 12, 1, 8, 0, 0, tzinfo=timezone.utc)
    tx_rows: list[dict[str, Any]] = []
    manifest_scenarios: list[dict[str, Any]] = []
    ground_truth_scenarios: list[dict[str, Any]] = []

    tx_counter = 1
    log_ref_counter = 1

    # Reserve ~240-360 anomalous rows across scenarios (scaled if smaller total_transactions requested).
    per_scenario_tx = max(3, min(10, total_transactions // (scenario_count * 5)))

    for idx in range(scenario_count):
        template = SCENARIO_TEMPLATES[idx % len(SCENARIO_TEMPLATES)]
        variant = idx // len(SCENARIO_TEMPLATES)
        category = template["category"]
        scenario_id = f"SCN-{idx + 1:03d}"

        # Feature CORP102 prominently on the first legal entity mismatch scenario (matches spec example).
        if category == "legal_entity_mismatch" and variant == 0:
            corp_id = "CORP102"
        elif category == "invalid_corporate_id" and variant == 2:
            corp_id = "CORP115"  # Inactive entity
        else:
            corp_id = active_corps[(idx * 3 + 1) % len(active_corps)]

        entity = entity_map[corp_id]
        corp_accounts = accounts_by_corp[corp_id]
        primary_acct = next((a for a in corp_accounts if a["status"] == "ACTIVE"), corp_accounts[0])

        scn_tx_ids: list[str] = []
        scn_corr_ids: list[str] = []
        scn_log_refs: list[str] = []
        scenario_start = base_time + timedelta(hours=idx * 4)

        for j in range(per_scenario_tx):
            tx_id = f"TX-{tx_counter:06d}"
            tx_counter += 1
            corr_id = f"CORR-{idx + 1:03d}-{j + 1:03d}"
            tx_ts = (scenario_start + timedelta(minutes=j * 7)).isoformat()
            amount = round(rng.uniform(250.0, 25000.0), 2)
            expected_amount = amount
            currency = primary_acct["currency"]
            status = "FAILED"
            error_code = template["error_code"]
            service = template["service"]
            row_corp = corp_id
            row_le = entity["legal_entity_code"]
            row_acct = primary_acct["account_id"]
            payload: dict[str, Any] = {"scenario_hint_excluded": False, "batch": f"B-{idx + 1:02d}"}

            if category == "invalid_corporate_id":
                if variant != 2:
                    row_corp = f"CORP9{idx + 1:02d}"
            elif category == "legal_entity_mismatch":
                wrong_les = [e["legal_entity_code"] for e in entity_rows if e["legal_entity_code"] != row_le]
                row_le = wrong_les[(idx + j) % len(wrong_les)]
            elif category == "duplicate_transactions":
                # First record is canonical; subsequent alternate rows duplicate its tx_id.
                if j > 0 and j % 2 == 1:
                    tx_id = scn_tx_ids[0]
                    corr_id = scn_corr_ids[0]
                else:
                    status = "COMPLETED"
                    error_code = ""
            elif category == "missing_transaction_details":
                if j % 2 == 0:
                    row_acct = ""
                    corr_id = ""
                else:
                    row_le = ""
                    currency = ""
            elif category == "database_timeout":
                status = "TIMEOUT"
            elif category == "api_failure":
                status = "FAILED"
                payload["http_status"] = 503 if variant == 0 else (429 if variant == 1 else 502)
            elif category == "invalid_account_reference":
                if variant == 0:
                    closed = next((a for a in account_rows if a["status"] != "ACTIVE"), None)
                    row_acct = closed["account_id"] if closed else "ACC-9999"
                elif variant == 1:
                    other_acct = next(a for a in account_rows if a["corporate_id"] != corp_id)
                    row_acct = other_acct["account_id"]
                else:
                    row_acct = f"ACC-UNKNOWN-{idx + 1}"
            elif category == "amount_mismatch":
                if variant == 2:
                    currency = "GBP" if primary_acct["currency"] != "GBP" else "EUR"
                else:
                    expected_amount = round(amount + rng.uniform(12.5, 195.0), 2)
            elif category == "authentication_failure":
                status = "REJECTED"
                payload["auth_reason"] = "token_expired"
            elif category == "downstream_service_failure":
                status = "FAILED"
                payload["downstream_code"] = "ISO20022_REJECT"

            tx_rows.append(
                {
                    "tx_id": tx_id,
                    "corporate_id": row_corp,
                    "legal_entity_code": row_le,
                    "account_id": row_acct,
                    "amount": f"{amount:.2f}",
                    "expected_amount": f"{expected_amount:.2f}",
                    "currency": currency,
                    "status": status,
                    "error_code": error_code,
                    "correlation_id": corr_id,
                    "downstream_service": service,
                    "tx_timestamp": tx_ts,
                    "payload_json": json.dumps(payload),
                }
            )
            if tx_id not in scn_tx_ids:
                scn_tx_ids.append(tx_id)
            if corr_id and corr_id not in scn_corr_ids:
                scn_corr_ids.append(corr_id)

        # Reserve log reference IDs for Phase 2 log generation.
        reserved_logs = rng.randint(4, 7)
        for _ in range(reserved_logs):
            scn_log_refs.append(f"LOG-{log_ref_counter:05d}")
            log_ref_counter += 1

        root_cause = template["root_causes"][variant % len(template["root_causes"])]
        manifest_entry = {
            "scenario_id": scenario_id,
            "title": f"{category.replace('_', ' ').title()} ({corp_id})",
            "incident_category": category,
            "primary_corporate_id": corp_id,
            "primary_service": template["service"],
            "error_code": template["error_code"],
            "transaction_ids": scn_tx_ids,
            "correlation_ids": scn_corr_ids,
            "reserved_log_refs": scn_log_refs,
            "reserved_doc_ids": template["doc_ids"],
        }
        manifest_scenarios.append(manifest_entry)

        ground_truth_scenarios.append(
            {
                "scenario_id": scenario_id,
                "incident_category": category,
                "expected_root_cause": root_cause,
                "affected_transaction_ids": scn_tx_ids,
                "relevant_log_refs": scn_log_refs,
                "relevant_doc_ids": template["doc_ids"],
                "primary_corporate_id": corp_id,
                "primary_service": template["service"],
            }
        )

    # 4. Fill remaining rows with clean healthy baseline transactions up to total_transactions.
    while len(tx_rows) < total_transactions:
        tx_id = f"TX-{tx_counter:06d}"
        tx_counter += 1
        corp_id = rng.choice(active_corps)
        entity = entity_map[corp_id]
        active_accts = [a for a in accounts_by_corp[corp_id] if a["status"] == "ACTIVE"]
        acct = rng.choice(active_accts)
        amount = round(rng.uniform(50.0, 18000.0), 2)
        tx_ts = (base_time + timedelta(minutes=rng.randint(0, 60 * 24 * 14))).isoformat()
        tx_rows.append(
            {
                "tx_id": tx_id,
                "corporate_id": corp_id,
                "legal_entity_code": entity["legal_entity_code"],
                "account_id": acct["account_id"],
                "amount": f"{amount:.2f}",
                "expected_amount": f"{amount:.2f}",
                "currency": acct["currency"],
                "status": "COMPLETED",
                "error_code": "",
                "correlation_id": f"CORR-NORM-{tx_counter:06d}",
                "downstream_service": rng.choice(SERVICES),
                "tx_timestamp": tx_ts,
                "payload_json": json.dumps({"channel": rng.choice(("API", "BATCH", "PORTAL"))}),
            }
        )

    # Deterministic shuffle for realistic ingestion order.
    rng.shuffle(tx_rows)

    _write_csv(
        output_dir / "corporate_entities.csv",
        ["corporate_id", "legal_entity_code", "legal_entity_name", "country", "status"],
        entity_rows,
    )
    _write_csv(
        output_dir / "accounts.csv",
        ["account_id", "corporate_id", "currency", "status"],
        account_rows,
    )
    _write_csv(
        output_dir / "transactions.csv",
        [
            "tx_id",
            "corporate_id",
            "legal_entity_code",
            "account_id",
            "amount",
            "expected_amount",
            "currency",
            "status",
            "error_code",
            "correlation_id",
            "downstream_service",
            "tx_timestamp",
            "payload_json",
        ],
        tx_rows,
    )

    unique_tx_ids = len({r["tx_id"] for r in tx_rows})
    duplicate_rows = len(tx_rows) - unique_tx_ids

    manifest = {
        "schema_version": "1.0",
        "seed": seed,
        "generated_phase": "phase_1",
        "counts": {
            "corporate_entities": len(entity_rows),
            "accounts": len(account_rows),
            "transaction_rows": len(tx_rows),
            "unique_transaction_ids": unique_tx_ids,
            "injected_duplicate_rows": duplicate_rows,
            "scenarios": len(manifest_scenarios),
            "reserved_log_refs": log_ref_counter - 1,
            "reserved_doc_ids": 20,
        },
        "scenarios": manifest_scenarios,
    }
    (output_dir / "scenario_manifest.json").write_text(
        json.dumps(manifest, indent=2),
        encoding="utf-8",
    )

    ground_truth = {
        "_isolation_warning": (
            "EVALUATION ONLY. Never load this file into SQLite operational tables "
            "or expose it to the AI investigation pipeline."
        ),
        "seed": seed,
        "scenario_count": len(ground_truth_scenarios),
        "scenarios": ground_truth_scenarios,
    }
    (output_dir / "ground_truth.json").write_text(
        json.dumps(ground_truth, indent=2),
        encoding="utf-8",
    )

    return manifest["counts"]


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate Sentinel AI Phase 1 synthetic dataset.")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--transactions", type=int, default=2000)
    parser.add_argument("--scenarios", type=int, default=30)
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path(__file__).resolve().parent.parent / "datasets" / "generated",
    )
    args = parser.parse_args()
    counts = generate_dataset(
        output_dir=args.output_dir,
        seed=args.seed,
        total_transactions=args.transactions,
        scenario_count=args.scenarios,
    )
    print(json.dumps({"status": "ok", "seed": args.seed, "counts": counts}, indent=2))


if __name__ == "__main__":
    main()
