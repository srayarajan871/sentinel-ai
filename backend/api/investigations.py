"""Investigation execution, report retrieval, Ollama status, and human approval endpoints."""

import json

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import asc, desc, func, select
from sqlalchemy.orm import Session

from backend.agents.workflow import record_approval_decision, run_investigation
from backend.core.config import get_settings
from backend.core.ollama_client import OllamaClient
from backend.database.models import ApprovalRecord, Investigation, InvestigationStep
from backend.database.session import get_db
from backend.schemas.common import PaginatedResponse
from backend.schemas.investigation import (
    ApprovalDecisionRequest,
    ApprovalRecordRead,
    InvestigationDetail,
    InvestigationRead,
    InvestigationReport,
    InvestigationRunRequest,
    InvestigationStepRead,
    OllamaStatusResponse,
    ToolCallTrace,
)


router = APIRouter(prefix="/investigations", tags=["investigations"])


def _serialize_investigation_summary(row: Investigation) -> InvestigationRead:
    return InvestigationRead(
        investigation_id=row.investigation_id,
        incident_id=row.incident_id,
        query=row.query,
        synthesis_mode=row.synthesis_mode,
        model_name=row.model_name,
        is_mock=row.is_mock,
        state=row.state,
        error_category=row.error_category,
        approval_status=row.approval_status,
        confidence_score=row.confidence_score,
        confidence_label=row.confidence_label,
        latency_ms=row.latency_ms,
        peak_ram_mb=row.peak_ram_mb,
        tokens_generated=row.tokens_generated,
        created_at=row.created_at,
    )


@router.get("/ollama/status", response_model=OllamaStatusResponse)
def ollama_status(db: Session = Depends(get_db)) -> OllamaStatusResponse:
    """Check whether local Ollama and the configured model are available plus last inference."""
    client = OllamaClient()
    reachable, models, err = client.list_models(timeout=0.4)
    target_base = client.model_name.split(":")[0]
    model_avail = reachable and any(
        m == client.model_name or m.split(":")[0] == target_base for m in models
    )
    last_llm = db.scalar(
        select(Investigation)
        .where(Investigation.synthesis_mode == "ollama_llm")
        .order_by(desc(Investigation.created_at))
        .limit(1)
    )
    return OllamaStatusResponse(
        base_url=client.base_url,
        target_model=client.model_name,
        reachable=reachable,
        model_available=model_avail,
        available_models=models,
        last_successful_inference_at=last_llm.created_at if last_llm else None,
        last_inference_model=last_llm.model_name if last_llm else None,
        error=err,
    )


@router.post("/run", response_model=InvestigationReport)
def execute_investigation(
    payload: InvestigationRunRequest,
    db: Session = Depends(get_db),
) -> InvestigationReport:
    """Run the sequential 3-agent investigation workflow and persist the report."""
    return run_investigation(db=db, request=payload)


@router.get("", response_model=PaginatedResponse[InvestigationRead])
def list_investigations(
    incident_id: str | None = Query(default=None),
    approval_status: str | None = Query(default=None),
    error_category: str | None = Query(default=None),
    synthesis_mode: str | None = Query(default=None),
    limit: int = Query(default=get_settings().default_page_size, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> PaginatedResponse[InvestigationRead]:
    """List persisted investigation runs with pagination."""
    stmt = select(Investigation)
    count_stmt = select(func.count(Investigation.investigation_id))

    if incident_id:
        stmt = stmt.where(Investigation.incident_id == incident_id)
        count_stmt = count_stmt.where(Investigation.incident_id == incident_id)
    if approval_status:
        stmt = stmt.where(Investigation.approval_status == approval_status)
        count_stmt = count_stmt.where(Investigation.approval_status == approval_status)
    if error_category:
        stmt = stmt.where(Investigation.error_category == error_category)
        count_stmt = count_stmt.where(Investigation.error_category == error_category)
    if synthesis_mode:
        stmt = stmt.where(Investigation.synthesis_mode == synthesis_mode)
        count_stmt = count_stmt.where(Investigation.synthesis_mode == synthesis_mode)

    total = int(db.scalar(count_stmt) or 0)
    rows = db.scalars(stmt.order_by(desc(Investigation.created_at)).limit(limit).offset(offset)).all()
    return PaginatedResponse(
        items=[_serialize_investigation_summary(r) for r in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/{investigation_id}", response_model=InvestigationDetail)
def get_investigation(
    investigation_id: str,
    db: Session = Depends(get_db),
) -> InvestigationDetail:
    """Retrieve a full investigation report, ordered agent steps, and approval audit trail."""
    inv = db.get(Investigation, investigation_id)
    if inv is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Investigation '{investigation_id}' not found.",
        )

    steps = db.scalars(
        select(InvestigationStep)
        .where(InvestigationStep.investigation_id == investigation_id)
        .order_by(asc(InvestigationStep.step_order))
    ).all()
    approvals = db.scalars(
        select(ApprovalRecord)
        .where(ApprovalRecord.investigation_id == investigation_id)
        .order_by(asc(ApprovalRecord.id))
    ).all()

    base = _serialize_investigation_summary(inv).model_dump()
    return InvestigationDetail(
        **base,
        report=InvestigationReport.model_validate_json(inv.report_json),
        steps=[
            InvestigationStepRead(
                step_order=s.step_order,
                agent_name=s.agent_name,
                state_transition=s.state_transition,
                tool_calls=[ToolCallTrace.model_validate(tc) for tc in json.loads(s.tool_calls_json or "[]")],
                output=json.loads(s.output_json or "{}"),
                duration_ms=s.duration_ms,
                status=s.status,
            )
            for s in steps
        ],
        approval_history=[ApprovalRecordRead.model_validate(a) for a in approvals],
    )


@router.post("/{investigation_id}/decision", response_model=ApprovalRecordRead)
def submit_approval_decision(
    investigation_id: str,
    payload: ApprovalDecisionRequest,
    db: Session = Depends(get_db),
) -> ApprovalRecordRead:
    """Record human approval or rejection for corrective actions (never auto-executes)."""
    try:
        record = record_approval_decision(db=db, investigation_id=investigation_id, payload=payload)
        return ApprovalRecordRead.model_validate(record)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
