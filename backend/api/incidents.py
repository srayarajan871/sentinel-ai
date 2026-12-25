"""Incident identification, creation, listing, and detail API endpoints."""

import json
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from backend.agents.workflow import detect_incidents_from_db, serialize_incident
from backend.core.config import get_settings
from backend.database.models import Incident
from backend.database.session import get_db
from backend.ingestion.simulator import FAULT_PROFILES, simulate_live_incident
from backend.schemas.common import PaginatedResponse
from backend.schemas.investigation import (
    IncidentCreate,
    IncidentDetectResponse,
    IncidentRead,
    SimulateIncidentRequest,
    SimulateIncidentResponse,
)


router = APIRouter(prefix="/incidents", tags=["incidents"])


@router.get("", response_model=PaginatedResponse[IncidentRead])
def list_incidents(
    inc_status: str | None = Query(default=None, alias="status"),
    category: str | None = Query(default=None),
    corporate_id: str | None = Query(default=None),
    severity: str | None = Query(default=None),
    limit: int = Query(default=get_settings().default_page_size, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> PaginatedResponse[IncidentRead]:
    """List tracked incidents with pagination and filters."""
    stmt = select(Incident)
    count_stmt = select(func.count(Incident.incident_id))

    if inc_status:
        stmt = stmt.where(Incident.status == inc_status.lower())
        count_stmt = count_stmt.where(Incident.status == inc_status.lower())
    if category:
        stmt = stmt.where(Incident.category == category)
        count_stmt = count_stmt.where(Incident.category == category)
    if corporate_id:
        stmt = stmt.where(Incident.primary_corporate_id == corporate_id.upper())
        count_stmt = count_stmt.where(Incident.primary_corporate_id == corporate_id.upper())
    if severity:
        stmt = stmt.where(Incident.severity == severity.upper())
        count_stmt = count_stmt.where(Incident.severity == severity.upper())

    total = int(db.scalar(count_stmt) or 0)
    rows = db.scalars(stmt.order_by(desc(Incident.created_at)).limit(limit).offset(offset)).all()
    return PaginatedResponse(
        items=[serialize_incident(r) for r in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.post("", response_model=IncidentRead, status_code=status.HTTP_201_CREATED)
def create_incident(
    payload: IncidentCreate,
    db: Session = Depends(get_db),
) -> IncidentRead:
    """Create an incident record manually."""
    inc = Incident(
        incident_id=f"INC-{uuid.uuid4().hex[:8].upper()}",
        title=payload.title,
        query=payload.query,
        category=payload.category,
        primary_corporate_id=payload.primary_corporate_id.upper() if payload.primary_corporate_id else None,
        primary_service=payload.primary_service,
        severity=payload.severity,
        status="open",
        scope_json=json.dumps(payload.scope),
    )
    db.add(inc)
    db.commit()
    db.refresh(inc)
    return serialize_incident(inc)


@router.post("/detect", response_model=IncidentDetectResponse)
def detect_incidents(db: Session = Depends(get_db)) -> IncidentDetectResponse:
    """Deterministically group failing transactions and findings into incidents."""
    return detect_incidents_from_db(db)


@router.get("/simulate/scenarios", response_model=list[str])
def list_simulation_scenarios() -> list[str]:
    """Return available live outage fault profiles."""
    return sorted(FAULT_PROFILES.keys())


@router.post("/simulate", response_model=SimulateIncidentResponse, status_code=status.HTTP_201_CREATED)
def trigger_live_simulation(
    payload: SimulateIncidentRequest | None = None,
    db: Session = Depends(get_db),
) -> SimulateIncidentResponse:
    """Emit blind failing transactions, auto-generated microservice logs, noise, and an unlabelled incident."""
    req = payload or SimulateIncidentRequest()
    try:
        result = simulate_live_incident(
            db=db,
            scenario_key=req.scenario_key,
            corporate_id=req.corporate_id,
            tx_count=req.tx_count,
            noise_logs=req.noise_logs,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    return SimulateIncidentResponse(
        incident=serialize_incident(result["incident"]),
        tx_ids=result["tx_ids"],
        correlation_ids=result["correlation_ids"],
        failure_logs_emitted=result["failure_logs_emitted"],
        noise_logs_emitted=result["noise_logs_emitted"],
        hidden_error_code_omitted_from_tx=result["hidden_error_code_omitted_from_tx"],
        operator_check_only_fault_key=result["operator_check_only_fault_key"],
    )


@router.get("/{incident_id}", response_model=IncidentRead)
def get_incident(
    incident_id: str,
    db: Session = Depends(get_db),
) -> IncidentRead:
    """Retrieve a single incident by ID."""
    inc = db.get(Incident, incident_id)
    if inc is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Incident '{incident_id}' not found.",
        )
    return serialize_incident(inc)
