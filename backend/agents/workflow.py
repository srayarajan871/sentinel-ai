"""Sequential 3-agent incident investigation workflow and incident auto-detection."""

from __future__ import annotations

from collections import defaultdict
import json
import re
import time
import uuid

from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from backend.agents.classifier import (
    CATEGORY_ALTERNATIVES,
    CATEGORY_ROOT_CAUSES,
    ERROR_CODE_TO_CATEGORY,
    build_corrective_actions,
    calculate_confidence,
    determine_primary_category,
    validate_cited_doc_ids,
)
from backend.agents.tools import (
    build_transaction_evidence,
    tool_correlate_logs,
    tool_query_findings,
    tool_query_transactions,
    tool_search_docs_fts5,
)
from backend.core.ollama_client import LLMProvider, OllamaClient
from backend.core.resource_monitor import capture_memory_snapshot
from backend.database.models import (
    ApprovalRecord,
    Incident,
    Investigation,
    InvestigationStep,
    Transaction,
    TransactionFinding,
)
from backend.schemas.investigation import (
    ApprovalDecisionRequest,
    EvidenceOutput,
    IncidentDetectResponse,
    IncidentRead,
    InvestigationReport,
    InvestigationRunRequest,
    SynthesisMode,
    TriageOutput,
)


CORP_RE = re.compile(r"\b(CORP\d+)\b", re.IGNORECASE)
TX_RE = re.compile(r"\b(TX-(?:LIVE-[A-Z0-9]+-\d+|\d+))\b", re.IGNORECASE)
CORR_RE = re.compile(r"\b(CORR-[A-Za-z0-9-]+)\b", re.IGNORECASE)
ERR_RE = re.compile(r"\b(ERR_[A-Z0-9_]+)\b", re.IGNORECASE)

KNOWN_SERVICES = (
    "entity-validation-service",
    "entity-routing-service",
    "idempotency-service",
    "schema-ingest-service",
    "ledger-db-gateway",
    "payments-api-gateway",
    "account-registry-service",
    "reconciliation-service",
    "auth-token-service",
    "clearing-house-adapter",
)

SYSTEM_RCA_PROMPT = (
    "You are Sentinel AI Root Cause Analysis Agent. Synthesize ONLY from the provided JSON evidence. "
    "Never invent transaction IDs, log IDs, or document IDs. Return strict JSON with keys: "
    "summary (str), probable_root_cause (str), alternative_explanations (list[str]), "
    "cited_doc_ids (list[str])."
)


def serialize_incident(row: Incident) -> IncidentRead:
    return IncidentRead(
        incident_id=row.incident_id,
        title=row.title,
        query=row.query,
        category=row.category,
        primary_corporate_id=row.primary_corporate_id,
        primary_service=row.primary_service,
        severity=row.severity,
        status=row.status,
        scope=json.loads(row.scope_json or "{}"),
        created_at=row.created_at,
    )


def detect_incidents_from_db(db: Session) -> IncidentDetectResponse:
    """Deterministically identify and group incidents from findings + failing transactions."""
    tx_rows = db.scalars(
        select(Transaction).where(
            Transaction.status.in_(("FAILED", "ERROR", "TIMEOUT", "REJECTED", "DECLINED"))
            | Transaction.error_code.is_not(None)
        )
    ).all()
    finding_tx_ids = set(db.scalars(select(TransactionFinding.tx_id)).all())
    tx_map = {t.tx_id: t for t in tx_rows}
    if finding_tx_ids:
        extra_txs = db.scalars(
            select(Transaction).where(Transaction.tx_id.in_(finding_tx_ids - set(tx_map.keys())))
        ).all()
        for t in extra_txs:
            tx_map[t.tx_id] = t

    # Group by (corporate_id, primary_error_code_or_service)
    groups: dict[tuple[str, str], list[Transaction]] = defaultdict(list)
    for tx in tx_map.values():
        corp = tx.corporate_id or "UNKNOWN_CORP"
        err_key = (tx.error_code or "").strip() or (tx.downstream_service or "unknown_service")
        groups[(corp, err_key)].append(tx)

    existing_keys: set[tuple[str | None, str | None]] = set()
    for inc in db.scalars(select(Incident)).all():
        scope = json.loads(inc.scope_json or "{}")
        existing_keys.add((inc.primary_corporate_id, scope.get("group_key")))

    created: list[Incident] = []
    skipped = 0
    for (corp, err_key), txs in sorted(groups.items()):
        if (corp, err_key) in existing_keys:
            skipped += 1
            continue
        category = ERROR_CODE_TO_CATEGORY.get(err_key, "downstream_service_failure")
        service = next((t.downstream_service for t in txs if t.downstream_service), None)
        severity = "CRITICAL" if any(t.status == "TIMEOUT" for t in txs) or len(txs) >= 10 else "HIGH"
        inc_id = f"INC-{uuid.uuid4().hex[:8].upper()}"
        title = f"{category.replace('_', ' ').title()} affecting {corp} ({len(txs)} tx)"
        query = (
            f"Why are transactions associated with corporate ID {corp} failing "
            f"with {err_key}, and what is the probable root cause?"
        )
        inc = Incident(
            incident_id=inc_id,
            title=title,
            query=query,
            category=category,
            primary_corporate_id=None if corp == "UNKNOWN_CORP" else corp,
            primary_service=service,
            severity=severity,
            status="open",
            scope_json=json.dumps(
                {
                    "group_key": err_key,
                    "tx_count": len(txs),
                    "tx_ids": sorted(t.tx_id for t in txs)[:50],
                }
            ),
        )
        db.add(inc)
        created.append(inc)

    db.commit()
    for inc in created:
        db.refresh(inc)

    return IncidentDetectResponse(
        incidents_created=len(created),
        incidents_skipped_existing=skipped,
        incidents=[serialize_incident(inc) for inc in created],
    )


def _run_triage_agent(request: InvestigationRunRequest) -> TriageOutput:
    """Agent 1: Parse query and determine deterministic investigation scope."""
    q = request.query
    corp_ids = sorted({m.upper() for m in CORP_RE.findall(q)})
    if request.corporate_id and request.corporate_id.upper() not in corp_ids:
        corp_ids.append(request.corporate_id.upper())
    tx_ids = sorted({m.upper() for m in TX_RE.findall(q)})
    if request.tx_ids:
        for tid in request.tx_ids:
            up = tid.upper()
            if up not in tx_ids:
                tx_ids.append(up)
    corr_ids = sorted({m.upper() for m in CORR_RE.findall(q)})
    err_codes = sorted({m.upper() for m in ERR_RE.findall(q)})
    q_lower = q.lower()
    services = [s for s in KNOWN_SERVICES if s in q_lower or s.replace("-", " ") in q_lower]

    suspected = [ERROR_CODE_TO_CATEGORY[c] for c in err_codes if c in ERROR_CODE_TO_CATEGORY]
    for cat in CATEGORY_ROOT_CAUSES:
        if cat.replace("_", " ") in q_lower and cat not in suspected:
            suspected.append(cat)

    scope_parts: list[str] = []
    if corp_ids:
        scope_parts.append(f"corporates={corp_ids}")
    if tx_ids:
        scope_parts.append(f"tx_ids={len(tx_ids)}")
    if corr_ids:
        scope_parts.append(f"corr_ids={corr_ids}")
    if err_codes:
        scope_parts.append(f"error_codes={err_codes}")
    if services:
        scope_parts.append(f"services={services}")

    return TriageOutput(
        original_query=q,
        corporate_ids=corp_ids,
        explicit_tx_ids=tx_ids,
        explicit_correlation_ids=corr_ids,
        services_mentioned=services,
        error_codes_mentioned=err_codes,
        suspected_categories=suspected,
        scope_summary=", ".join(scope_parts) if scope_parts else "broad_query_scope",
    )


def _run_evidence_agent(
    db: Session,
    triage: TriageOutput,
    request: InvestigationRunRequest,
) -> EvidenceOutput:
    """Agent 2: Invoke typed tools sequentially to gather transactions, findings, logs, and docs."""
    tool_calls = []

    tx_rows, total_txs, t_tx = tool_query_transactions(
        db=db,
        corporate_ids=triage.corporate_ids,
        tx_ids=triage.explicit_tx_ids,
        correlation_ids=triage.explicit_correlation_ids,
        include_only_anomalies=True,
        max_rows=request.max_tx_evidence,
    )
    tool_calls.append(t_tx)

    scoped_tx_ids = sorted({t.tx_id for t in tx_rows} | set(triage.explicit_tx_ids))
    scoped_corr_ids = sorted(
        {t.correlation_id for t in tx_rows if t.correlation_id} | set(triage.explicit_correlation_ids)
    )

    findings, by_rule, by_cat, t_find = tool_query_findings(db=db, tx_ids=scoped_tx_ids)
    tool_calls.append(t_find)

    log_items, total_logs, log_err_counts, t_log = tool_correlate_logs(
        db=db,
        tx_ids=scoped_tx_ids,
        correlation_ids=scoped_corr_ids,
        corporate_ids=triage.corporate_ids,
        max_rows=request.max_log_evidence,
    )
    tool_calls.append(t_log)

    tx_evidence = build_transaction_evidence(tx_rows, findings)
    services = sorted(
        {t.downstream_service for t in tx_rows if t.downstream_service}
        | {l.service for l in log_items if l.service}
        | set(triage.services_mentioned)
    )

    # Compose grounded FTS5 search query from observed signals (not raw guesses).
    doc_terms: list[str] = list(triage.error_codes_mentioned)
    doc_terms.extend(log_err_counts.keys())
    doc_terms.extend(t.error_code for t in tx_rows if t.error_code)
    doc_terms.extend(services)
    doc_terms.extend(k.replace("_", " ") for k in by_cat.keys() if k != "downstream_service_failure")
    if not doc_terms:
        doc_terms.append(request.query)
    doc_query = " ".join(dict.fromkeys(doc_terms))[:300]

    doc_items, t_doc = tool_search_docs_fts5(db=db, query=doc_query, top_k=request.top_k_docs)
    tool_calls.append(t_doc)

    # Do not return unrelated random docs when there is zero tx/log/finding evidence
    # and the query matched nothing meaningfully.
    if not tx_evidence and not log_items and not findings and (not doc_items or doc_items[0].score < 0.25):
        doc_items = []

    return EvidenceOutput(
        affected_tx_ids=[t.tx_id for t in tx_rows],
        correlation_ids=scoped_corr_ids,
        finding_counts_by_rule=by_rule,
        finding_counts_by_category=by_cat,
        log_error_code_counts=log_err_counts,
        services_involved=services,
        transaction_evidence=tx_evidence,
        log_evidence=log_items,
        doc_evidence=doc_items,
        total_matching_transactions=total_txs,
        total_matching_logs=total_logs,
        tool_calls=tool_calls,
    )


def _synthesize_deterministic_report(
    investigation_id: str,
    request: InvestigationRunRequest,
    triage: TriageOutput,
    evidence: EvidenceOutput,
    fallback_reason: str | None,
) -> InvestigationReport:
    """Deterministic, evidence-grounded Agent 3 synthesis fallback."""
    category, insufficient = determine_primary_category(evidence)
    confidence = calculate_confidence(evidence, insufficient)
    doc_ids = [d.doc_id for d in evidence.doc_evidence]

    if insufficient:
        summary = (
            "Insufficient evidence found in transactions, rule findings, correlated logs, or "
            "documentation to support a root-cause conclusion."
        )
        root_cause = "Insufficient evidence to determine a definitive root cause."
        alternatives = [
            "Referenced corporate/transaction IDs may not have been ingested yet.",
            "Correlated application logs may be missing or outside the current dataset.",
        ]
    else:
        corp_label = ", ".join(triage.corporate_ids) if triage.corporate_ids else "multiple/unspecified entities"
        summary = (
            f"Investigated {evidence.total_matching_transactions} matching transaction(s) and "
            f"{evidence.total_matching_logs} correlated log entry/entries for {corp_label}. "
            f"Primary classification: {category} (heuristic confidence {confidence.label}: {confidence.score:.2f})."
        )
        root_cause = CATEGORY_ROOT_CAUSES.get(
            category,
            "Observed transaction failures and logs indicate a downstream processing anomaly.",
        )
        alternatives = CATEGORY_ALTERNATIVES.get(category, [])

    return InvestigationReport(
        incident_id=request.incident_id,
        investigation_id=investigation_id,
        query=request.query,
        summary=summary,
        affected_transaction_ids=evidence.affected_tx_ids,
        error_category=category,
        probable_root_cause=root_cause,
        insufficient_evidence=insufficient,
        transaction_evidence=evidence.transaction_evidence,
        application_log_evidence=evidence.log_evidence,
        documentation_references=evidence.doc_evidence,
        alternative_explanations=alternatives,
        recommended_corrective_actions=build_corrective_actions(category, doc_ids),
        confidence=confidence,
        approval_status="pending_approval",
        synthesis_mode="deterministic_fallback",
        model_name=None,
        is_mock=False,
        fallback_reason=fallback_reason,
        tokens_generated=None,
        ungrounded_citations_stripped=0,
    )


def _run_rca_agent(
    investigation_id: str,
    request: InvestigationRunRequest,
    triage: TriageOutput,
    evidence: EvidenceOutput,
    llm_provider: LLMProvider | None = None,
) -> InvestigationReport:
    """Agent 3: Use Ollama/mock LLM when available; fall back transparently to deterministic synthesis."""
    base_report = _synthesize_deterministic_report(
        investigation_id=investigation_id,
        request=request,
        triage=triage,
        evidence=evidence,
        fallback_reason=None if request.use_llm else "llm_disabled_by_request",
    )

    if not request.use_llm or base_report.insufficient_evidence:
        if base_report.insufficient_evidence and request.use_llm:
            base_report.fallback_reason = "skipped_llm_insufficient_evidence"
        return base_report

    provider = llm_provider or OllamaClient()
    available, reason = provider.is_available()
    if not available:
        base_report.fallback_reason = reason
        return base_report

    # Compact bounded prompt payload tuned for 2048-token context window.
    compact_evidence = {
        "query": request.query,
        "detected_category": base_report.error_category,
        "finding_counts_by_rule": evidence.finding_counts_by_rule,
        "log_error_codes": evidence.log_error_code_counts,
        "services": evidence.services_involved,
        "sample_tx_ids": evidence.affected_tx_ids[:8],
        "sample_logs": [
            {"ref": l.log_ref_id, "level": l.level, "code": l.error_code, "msg": l.message[:140]}
            for l in evidence.log_evidence[:8]
        ],
        "docs": [
            {"doc_id": d.doc_id, "title": d.title, "snippet": d.snippet[:160]}
            for d in evidence.doc_evidence[:3]
        ],
    }

    try:
        gen = provider.generate_json(
            prompt=json.dumps(compact_evidence),
            system_prompt=SYSTEM_RCA_PROMPT,
        )
        parsed = json.loads(gen.text)
        allowed_docs = {d.doc_id for d in evidence.doc_evidence}
        raw_cited = [str(x) for x in parsed.get("cited_doc_ids", [])]
        valid_docs, stripped = validate_cited_doc_ids(raw_cited, allowed_docs)

        mode: SynthesisMode = "mock_llm" if gen.is_mock else "ollama_llm"
        base_report.synthesis_mode = mode
        base_report.model_name = gen.model_name
        base_report.is_mock = gen.is_mock
        base_report.fallback_reason = None
        base_report.tokens_generated = gen.tokens_generated
        base_report.ungrounded_citations_stripped = stripped
        if isinstance(parsed.get("summary"), str) and parsed["summary"].strip():
            base_report.summary = parsed["summary"].strip()
        if isinstance(parsed.get("probable_root_cause"), str) and parsed["probable_root_cause"].strip():
            base_report.probable_root_cause = parsed["probable_root_cause"].strip()
        if isinstance(parsed.get("alternative_explanations"), list):
            base_report.alternative_explanations = [
                str(a).strip() for a in parsed["alternative_explanations"] if str(a).strip()
            ][:4]
        # Keep doc references strictly limited to actually retrieved docs.
        if valid_docs:
            base_report.documentation_references = [
                d for d in evidence.doc_evidence if d.doc_id in valid_docs
            ]
        return base_report
    except Exception as exc:
        base_report.fallback_reason = f"llm_generation_failed: {exc}"
        return base_report


def run_investigation(
    db: Session,
    request: InvestigationRunRequest,
    llm_provider: LLMProvider | None = None,
) -> InvestigationReport:
    """Execute the full sequential 3-agent workflow and persist audit history."""
    started_total = time.perf_counter()
    investigation_id = f"INV-{uuid.uuid4().hex[:10].upper()}"
    step_records: list[InvestigationStep] = []

    # Step 1: Triage Agent (RECEIVED -> TRIAGED)
    t1 = time.perf_counter()
    triage = _run_triage_agent(request)
    step_records.append(
        InvestigationStep(
            investigation_id=investigation_id,
            step_order=1,
            agent_name="triage_agent",
            state_transition="RECEIVED->TRIAGED",
            tool_calls_json="[]",
            output_json=triage.model_dump_json(),
            duration_ms=round((time.perf_counter() - t1) * 1000, 2),
            status="completed",
        )
    )

    # Step 2: Evidence Investigation Agent (TRIAGED -> EVIDENCE_GATHERED)
    t2 = time.perf_counter()
    evidence = _run_evidence_agent(db, triage, request)
    step_records.append(
        InvestigationStep(
            investigation_id=investigation_id,
            step_order=2,
            agent_name="evidence_investigation_agent",
            state_transition="TRIAGED->EVIDENCE_GATHERED",
            tool_calls_json=json.dumps([tc.model_dump() for tc in evidence.tool_calls]),
            output_json=json.dumps(
                {
                    "affected_tx_count": len(evidence.affected_tx_ids),
                    "total_matching_transactions": evidence.total_matching_transactions,
                    "total_matching_logs": evidence.total_matching_logs,
                    "finding_counts_by_rule": evidence.finding_counts_by_rule,
                    "doc_ids": [d.doc_id for d in evidence.doc_evidence],
                }
            ),
            duration_ms=round((time.perf_counter() - t2) * 1000, 2),
            status="completed",
        )
    )

    # Step 3: Root Cause Analysis Agent (EVIDENCE_GATHERED -> AWAITING_APPROVAL)
    t3 = time.perf_counter()
    report = _run_rca_agent(investigation_id, request, triage, evidence, llm_provider=llm_provider)
    step_records.append(
        InvestigationStep(
            investigation_id=investigation_id,
            step_order=3,
            agent_name="root_cause_analysis_agent",
            state_transition="EVIDENCE_GATHERED->AWAITING_APPROVAL",
            tool_calls_json="[]",
            output_json=json.dumps(
                {
                    "error_category": report.error_category,
                    "synthesis_mode": report.synthesis_mode,
                    "confidence_score": report.confidence.score,
                    "insufficient_evidence": report.insufficient_evidence,
                    "ungrounded_citations_stripped": report.ungrounded_citations_stripped,
                }
            ),
            duration_ms=round((time.perf_counter() - t3) * 1000, 2),
            status="completed",
        )
    )

    total_ms = round((time.perf_counter() - started_total) * 1000, 2)
    mem = capture_memory_snapshot()

    inv_row = Investigation(
        investigation_id=investigation_id,
        incident_id=request.incident_id,
        query=request.query,
        synthesis_mode=report.synthesis_mode,
        model_name=report.model_name,
        is_mock=report.is_mock,
        state="awaiting_approval",
        error_category=report.error_category,
        approval_status="pending_approval",
        confidence_score=report.confidence.score,
        confidence_label=report.confidence.label,
        confidence_basis_json=report.confidence.model_dump_json(),
        report_json=report.model_dump_json(),
        latency_ms=total_ms,
        peak_ram_mb=mem.process_rss_mb,
        tokens_generated=report.tokens_generated,
    )
    db.add(inv_row)
    db.add_all(step_records)

    if request.incident_id:
        inc = db.get(Incident, request.incident_id)
        if inc is not None:
            inc.status = "awaiting_approval"

    db.commit()
    return report


def record_approval_decision(
    db: Session,
    investigation_id: str,
    payload: ApprovalDecisionRequest,
) -> ApprovalRecord:
    """Persist human approval/rejection decision in append-only audit trail.

    Never executes corrective actions automatically.
    """
    inv = db.get(Investigation, investigation_id)
    if inv is None:
        raise ValueError(f"Investigation '{investigation_id}' not found.")

    record = ApprovalRecord(
        investigation_id=investigation_id,
        decision=payload.decision,
        reviewer=payload.reviewer.strip(),
        feedback=payload.feedback.strip(),
    )
    db.add(record)

    inv.approval_status = payload.decision
    inv.state = "closed" if payload.decision == "approved" else "rejected"
    report_dict = json.loads(inv.report_json or "{}")
    report_dict["approval_status"] = payload.decision
    inv.report_json = json.dumps(report_dict)

    if inv.incident_id:
        inc = db.get(Incident, inv.incident_id)
        if inc is not None:
            inc.status = "closed" if payload.decision == "approved" else "open"

    db.commit()
    db.refresh(record)
    return record
