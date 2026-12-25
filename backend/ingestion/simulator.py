"""Live Incident Simulator emitting blind failing transactions and noisy microservice logs.

Simulates a real fintech outage where:
  1. Transactions arrive at the ledger with status=FAILED and NO error_code hint.
  2. Backend microservices automatically write structured logs directly into SQLite
     (alongside unrelated background noise logs) — no human file upload.
  3. An unlabelled incident (category=None) is opened for Sentinel AI to diagnose
     purely by correlating server logs against pre-existing Knowledge Base runbooks.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import hashlib
import json
import random
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.database.models import Account, CorporateEntity, Incident, LogEntry, Transaction
from backend.transaction_engine.analyzer import run_transaction_analysis


@dataclass(frozen=True)
class SimulatedFaultProfile:
    key: str
    service: str
    emitted_error_code: str
    severity: str
    fault_logs: tuple[tuple[str, str], ...]  # (level, message)
    wrong_legal_entity: bool = False
    tx_status: str = "FAILED"


FAULT_PROFILES: dict[str, SimulatedFaultProfile] = {
    "database_timeout": SimulatedFaultProfile(
        key="database_timeout",
        service="ledger-db-gateway",
        emitted_error_code="ERR_DB_TIMEOUT",
        severity="CRITICAL",
        tx_status="FAILED",
        fault_logs=(
            ("WARNING", "Connection pool utilization crossed 95 percent during settlement batch"),
            ("ERROR", "Ledger write timed out after 5000ms waiting on row lock"),
            ("CRITICAL", "Aborting transaction after exhausting DB connection retry budget"),
        ),
    ),
    "legal_entity_mismatch": SimulatedFaultProfile(
        key="legal_entity_mismatch",
        service="entity-routing-service",
        emitted_error_code="ERR_LEGAL_ENTITY_MISMATCH",
        severity="HIGH",
        tx_status="FAILED",
        wrong_legal_entity=True,
        fault_logs=(
            ("WARNING", "Stale client entity routing cache detected on worker-03"),
            ("ERROR", "Incoming legal_entity_code disagrees with master corporate registry"),
        ),
    ),
    "authentication_failure": SimulatedFaultProfile(
        key="authentication_failure",
        service="auth-token-service",
        emitted_error_code="ERR_AUTH_TOKEN_EXPIRED",
        severity="HIGH",
        tx_status="FAILED",
        fault_logs=(
            ("WARNING", "OAuth token refresh race detected under burst settlement load"),
            ("ERROR", "Bearer token rejected (HTTP 401): credential rotation mismatch on worker"),
        ),
    ),
    "api_failure": SimulatedFaultProfile(
        key="api_failure",
        service="payments-api-gateway",
        emitted_error_code="ERR_UPSTREAM_503",
        severity="HIGH",
        tx_status="FAILED",
        fault_logs=(
            ("WARNING", "Partner clearing endpoint rate-limit headroom below 10 percent"),
            ("ERROR", "Partner clearing API returned HTTP 503 Service Unavailable during dispatch"),
        ),
    ),
    "downstream_service_failure": SimulatedFaultProfile(
        key="downstream_service_failure",
        service="clearing-house-adapter",
        emitted_error_code="ERR_DOWNSTREAM_REJECT",
        severity="HIGH",
        tx_status="FAILED",
        fault_logs=(
            ("WARNING", "ISO-20022 remittance serializer flagged non-ASCII character"),
            ("ERROR", "Downstream clearing-house rejected payload after cutoff window check"),
        ),
    ),
}

NOISE_SERVICES = (
    "health-monitor",
    "reconciliation-service",
    "payments-api-gateway",
    "schema-ingest-service",
    "notification-worker",
)

NOISE_MESSAGES = (
    "Heartbeat check succeeded (12ms)",
    "Routine micro-batch reconciliation completed with zero drift",
    "OAuth JWKS metadata cache verified valid",
    "Scheduled metrics flush completed",
    "Background account sync heartbeat OK",
    "Transient network jitter recovered on retry 1",
)


def _hash_line(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def simulate_live_incident(
    db: Session,
    scenario_key: str | None = None,
    corporate_id: str | None = None,
    tx_count: int = 4,
    noise_logs: int = 18,
) -> dict:
    """Emit blind failing transactions, auto-generated logs, noise, and an unlabelled incident."""
    rng = random.Random()
    if scenario_key and scenario_key not in FAULT_PROFILES:
        valid = ", ".join(sorted(FAULT_PROFILES.keys()))
        raise ValueError(f"Unknown scenario_key '{scenario_key}'. Choose one of: {valid}")

    chosen_key = scenario_key or rng.choice(list(FAULT_PROFILES.keys()))
    profile = FAULT_PROFILES[chosen_key]

    # Pick an active corporate entity + active account from master tables.
    entity: CorporateEntity | None = None
    if corporate_id:
        entity = db.get(CorporateEntity, corporate_id.upper())
    if entity is None:
        active_entities = db.scalars(
            select(CorporateEntity).where(CorporateEntity.status == "ACTIVE")
        ).all()
        if not active_entities:
            raise ValueError("No active corporate entities found. Seed reference data first.")
        entity = next((e for e in active_entities if e.corporate_id == "CORP102"), active_entities[0])

    account = db.scalar(
        select(Account).where(Account.corporate_id == entity.corporate_id, Account.status == "ACTIVE").limit(1)
    )
    if account is None:
        raise ValueError(f"No active account found for {entity.corporate_id}.")

    run_tag = uuid.uuid4().hex[:6].upper()
    now = datetime.now(timezone.utc)
    tx_ids: list[str] = []
    corr_ids: list[str] = []
    failure_log_count = 0

    # 1. Insert blind failing transactions (error_code intentionally omitted!).
    for idx in range(tx_count):
        tx_id = f"TX-LIVE-{run_tag}-{idx + 1:02d}"
        corr_id = f"CORR-LIVE-{run_tag}-{idx + 1:02d}"
        tx_ts = now - timedelta(seconds=(tx_count - idx) * 20)
        le_code = "LE-EU-99" if (profile.wrong_legal_entity and entity.legal_entity_code != "LE-EU-99") else (
            "LE-APAC-88" if profile.wrong_legal_entity else entity.legal_entity_code
        )

        tx = Transaction(
            tx_id=tx_id,
            corporate_id=entity.corporate_id,
            legal_entity_code=le_code,
            account_id=account.account_id,
            amount=round(rng.uniform(450.0, 14500.0), 2),
            expected_amount=None,
            currency=account.currency,
            status=profile.tx_status,
            error_code=None,  # Intentionally blind — no answer leaked in ledger row!
            correlation_id=corr_id,
            downstream_service="payments-api-gateway",  # Generic entry point, not fault service!
            tx_timestamp=tx_ts,
            payload_json=json.dumps({"channel": "LIVE_SIM", "run_tag": run_tag}),
        )
        db.add(tx)
        tx_ids.append(tx_id)
        corr_ids.append(corr_id)

        # 2. Microservice automatically emits correlated failure logs into the log stream.
        for l_idx, (lvl, msg) in enumerate(profile.fault_logs):
            log_ref = f"LOG-LIVE-{run_tag}-{idx + 1:02d}-{l_idx + 1}"
            log_ts = tx_ts + timedelta(seconds=l_idx * 2 + 1)
            raw_obj = {
                "timestamp": log_ts.isoformat(),
                "level": lvl,
                "service": profile.service,
                "log_ref_id": log_ref,
                "correlation_id": corr_id,
                "tx_id": tx_id,
                "corporate_id": entity.corporate_id,
                "error_code": profile.emitted_error_code,
                "message": msg,
                "source": "auto_emitted_microservice",
            }
            raw_line = json.dumps(raw_obj)
            db.add(
                LogEntry(
                    log_ref_id=log_ref,
                    dedup_hash=_hash_line(raw_line),
                    log_timestamp=log_ts,
                    level=lvl,
                    classification="error" if lvl in ("ERROR", "CRITICAL") else "warning",
                    service=profile.service,
                    correlation_id=corr_id,
                    tx_id=tx_id,
                    corporate_id=entity.corporate_id,
                    error_code=profile.emitted_error_code,
                    message=msg,
                    raw_format="json",
                    raw_line=raw_line,
                    metadata_json=json.dumps({"origin": "microservice_emitter", "run_tag": run_tag}),
                )
            )
            failure_log_count += 1

    # 3. Emit unrelated background noise logs to simulate a real noisy production stream.
    noise_emitted = 0
    for n_idx in range(noise_logs):
        n_svc = rng.choice(NOISE_SERVICES)
        n_lvl = "WARNING" if n_idx % 7 == 0 else ("DEBUG" if n_idx % 4 == 0 else "INFO")
        n_msg = rng.choice(NOISE_MESSAGES)
        n_ts = now - timedelta(seconds=rng.randint(5, 180))
        n_ref = f"LOG-NOISE-{run_tag}-{n_idx + 1:02d}"
        raw_line = json.dumps(
            {
                "timestamp": n_ts.isoformat(),
                "level": n_lvl,
                "service": n_svc,
                "log_ref_id": n_ref,
                "message": n_msg,
                "source": "background_noise",
            }
        )
        db.add(
            LogEntry(
                log_ref_id=n_ref,
                dedup_hash=_hash_line(raw_line),
                log_timestamp=n_ts,
                level=n_lvl,
                classification="warning" if n_lvl == "WARNING" else ("debug" if n_lvl == "DEBUG" else "info"),
                service=n_svc,
                correlation_id=None,
                tx_id=None,
                corporate_id=None,
                error_code=None,
                message=n_msg,
                raw_format="json",
                raw_line=raw_line,
                metadata_json=json.dumps({"origin": "background_noise", "run_tag": run_tag}),
            )
        )
        noise_emitted += 1

    db.flush()

    # 4. Run deterministic rules ONLY on the newly emitted transactions.
    run_transaction_analysis(db=db, tx_ids=tx_ids)

    # 5. Open an UNLABELLED incident (category=None, service=None — no leaked root cause!).
    inc_id = f"INC-LIVE-{run_tag}"
    inc_query = (
        f"Unexplained failures detected for corporate ID {entity.corporate_id} "
        f"({', '.join(tx_ids)}). Determine the probable root cause from telemetry and runbooks."
    )
    incident = Incident(
        incident_id=inc_id,
        title=f"Unclassified Live Outage — {entity.corporate_id} ({len(tx_ids)} failed tx)",
        query=inc_query,
        category=None,  # Blind — Sentinel must discover this itself!
        primary_corporate_id=entity.corporate_id,
        primary_service=None,
        severity=profile.severity,
        status="open",
        scope_json=json.dumps(
            {
                "origin": "live_simulator",
                "run_tag": run_tag,
                "tx_ids": tx_ids,
                "correlation_ids": corr_ids,
                "error_code_omitted_from_tx": True,
            }
        ),
    )
    db.add(incident)
    db.commit()
    db.refresh(incident)

    return {
        "incident": incident,
        "tx_ids": tx_ids,
        "correlation_ids": corr_ids,
        "failure_logs_emitted": failure_log_count,
        "noise_logs_emitted": noise_emitted,
        "hidden_error_code_omitted_from_tx": True,
        "operator_check_only_fault_key": chosen_key,
    }
