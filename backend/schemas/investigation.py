"""Pydantic schemas for incidents, sequential agents, reports, and human approval."""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


Severity = Literal["LOW", "MEDIUM", "HIGH", "CRITICAL"]
ApprovalDecision = Literal["approved", "rejected"]
SynthesisMode = Literal["ollama_llm", "deterministic_fallback", "mock_llm"]


class IncidentCreate(BaseModel):
    """Manual incident creation payload."""

    title: str = Field(min_length=3, max_length=255)
    query: str = Field(min_length=5, max_length=2000)
    category: str | None = Field(default=None, max_length=64)
    primary_corporate_id: str | None = Field(default=None, max_length=64)
    primary_service: str | None = Field(default=None, max_length=64)
    severity: Severity = "MEDIUM"
    scope: dict[str, Any] = Field(default_factory=dict)


class IncidentRead(BaseModel):
    """Read schema for persisted incidents."""

    model_config = ConfigDict(from_attributes=True)

    incident_id: str
    title: str
    query: str
    category: str | None
    primary_corporate_id: str | None
    primary_service: str | None
    severity: str
    status: str
    scope: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime


class IncidentDetectResponse(BaseModel):
    """Summary returned after deterministic incident detection and grouping."""

    incidents_created: int
    incidents_skipped_existing: int
    incidents: list[IncidentRead] = Field(default_factory=list)


class SimulateIncidentRequest(BaseModel):
    """Parameters for firing a realistic blind live outage simulation."""

    scenario_key: str | None = Field(default=None, max_length=64)
    corporate_id: str | None = Field(default=None, max_length=64)
    tx_count: int = Field(default=4, ge=1, le=10)
    noise_logs: int = Field(default=18, ge=0, le=50)


class SimulateIncidentResponse(BaseModel):
    """Result after emitting blind transactions, auto-generated logs, and noise."""

    incident: IncidentRead
    tx_ids: list[str]
    correlation_ids: list[str]
    failure_logs_emitted: int
    noise_logs_emitted: int
    hidden_error_code_omitted_from_tx: bool
    operator_check_only_fault_key: str


class TriageOutput(BaseModel):
    """Typed output of Agent 1 (Triage Agent)."""

    original_query: str
    corporate_ids: list[str] = Field(default_factory=list)
    explicit_tx_ids: list[str] = Field(default_factory=list)
    explicit_correlation_ids: list[str] = Field(default_factory=list)
    services_mentioned: list[str] = Field(default_factory=list)
    error_codes_mentioned: list[str] = Field(default_factory=list)
    suspected_categories: list[str] = Field(default_factory=list)
    scope_summary: str


class ToolCallTrace(BaseModel):
    """Structured record of an explicit tool invocation by an agent."""

    tool_name: str
    arguments: dict[str, Any] = Field(default_factory=dict)
    result_count: int = 0
    duration_ms: float = 0.0


class TransactionEvidenceItem(BaseModel):
    """Attributed transaction evidence snippet."""

    tx_id: str
    corporate_id: str | None = None
    legal_entity_code: str | None = None
    account_id: str | None = None
    amount: float | None = None
    currency: str | None = None
    status: str
    error_code: str | None = None
    correlation_id: str | None = None
    downstream_service: str | None = None
    finding_codes: list[str] = Field(default_factory=list)
    finding_messages: list[str] = Field(default_factory=list)


class LogEvidenceItem(BaseModel):
    """Attributed application log evidence snippet."""

    log_ref_id: str | None = None
    log_timestamp: datetime | None = None
    level: str
    service: str | None = None
    correlation_id: str | None = None
    tx_id: str | None = None
    error_code: str | None = None
    message: str


class DocEvidenceItem(BaseModel):
    """Attributed FTS5 documentation reference."""

    doc_id: str
    chunk_id: str
    title: str
    service: str | None = None
    score: float
    retrieval_method: str
    snippet: str


class EvidenceOutput(BaseModel):
    """Typed output of Agent 2 (Evidence Investigation Agent)."""

    affected_tx_ids: list[str] = Field(default_factory=list)
    correlation_ids: list[str] = Field(default_factory=list)
    finding_counts_by_rule: dict[str, int] = Field(default_factory=dict)
    finding_counts_by_category: dict[str, int] = Field(default_factory=dict)
    log_error_code_counts: dict[str, int] = Field(default_factory=dict)
    services_involved: list[str] = Field(default_factory=list)
    transaction_evidence: list[TransactionEvidenceItem] = Field(default_factory=list)
    log_evidence: list[LogEvidenceItem] = Field(default_factory=list)
    doc_evidence: list[DocEvidenceItem] = Field(default_factory=list)
    total_matching_transactions: int = 0
    total_matching_logs: int = 0
    tool_calls: list[ToolCallTrace] = Field(default_factory=list)


class ConfidenceAssessment(BaseModel):
    """Transparent heuristic confidence breakdown (not a calibrated probability)."""

    score: float = Field(ge=0.0, le=1.0)
    label: Literal["LOW", "MEDIUM", "HIGH"]
    deterministic_rule_strength: float = Field(ge=0.0, le=1.0)
    log_correlation_coverage: float = Field(ge=0.0, le=1.0)
    doc_support_score: float = Field(ge=0.0, le=1.0)
    weights: dict[str, float] = Field(
        default_factory=lambda: {
            "deterministic_rule_strength": 0.40,
            "log_correlation_coverage": 0.35,
            "doc_support_score": 0.25,
        }
    )
    interpretation: str


class CorrectiveAction(BaseModel):
    """Recommended corrective action requiring explicit human approval."""

    action_id: str
    title: str
    description: str
    priority: Literal["LOW", "MEDIUM", "HIGH", "CRITICAL"] = "MEDIUM"
    execution_mode: Literal["manual_approval_required"] = "manual_approval_required"
    supporting_doc_ids: list[str] = Field(default_factory=list)


class InvestigationReport(BaseModel):
    """Structured evidence-backed incident investigation report."""

    incident_id: str | None = None
    investigation_id: str
    query: str
    summary: str
    affected_transaction_ids: list[str] = Field(default_factory=list)
    error_category: str
    probable_root_cause: str
    insufficient_evidence: bool = False
    transaction_evidence: list[TransactionEvidenceItem] = Field(default_factory=list)
    application_log_evidence: list[LogEvidenceItem] = Field(default_factory=list)
    documentation_references: list[DocEvidenceItem] = Field(default_factory=list)
    alternative_explanations: list[str] = Field(default_factory=list)
    recommended_corrective_actions: list[CorrectiveAction] = Field(default_factory=list)
    confidence: ConfidenceAssessment
    approval_status: Literal["pending_approval", "approved", "rejected"] = "pending_approval"
    synthesis_mode: SynthesisMode
    model_name: str | None = None
    is_mock: bool = False
    fallback_reason: str | None = None
    tokens_generated: int | None = None
    ungrounded_citations_stripped: int = 0


class InvestigationRunRequest(BaseModel):
    """Request payload to execute the sequential 3-agent investigation workflow."""

    query: str = Field(min_length=5, max_length=2000)
    incident_id: str | None = None
    corporate_id: str | None = None
    tx_ids: list[str] | None = None
    use_llm: bool = True
    top_k_docs: int = Field(default=3, ge=1, le=6)
    max_tx_evidence: int = Field(default=15, ge=1, le=50)
    max_log_evidence: int = Field(default=20, ge=1, le=50)


class InvestigationStepRead(BaseModel):
    """Read schema for an ordered agent step trace."""

    step_order: int
    agent_name: str
    state_transition: str
    tool_calls: list[ToolCallTrace] = Field(default_factory=list)
    output: dict[str, Any] = Field(default_factory=dict)
    duration_ms: float
    status: str


class ApprovalDecisionRequest(BaseModel):
    """Reviewer approval or rejection decision payload."""

    decision: ApprovalDecision
    reviewer: str = Field(min_length=1, max_length=128)
    feedback: str = Field(default="", max_length=2000)


class ApprovalRecordRead(BaseModel):
    """Read schema for append-only human approval audit entries."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    investigation_id: str
    decision: str
    reviewer: str
    feedback: str
    created_at: datetime


class InvestigationRead(BaseModel):
    """Compact read schema for investigation history listings."""

    investigation_id: str
    incident_id: str | None
    query: str
    synthesis_mode: str
    model_name: str | None
    is_mock: bool
    state: str
    error_category: str
    approval_status: str
    confidence_score: float
    confidence_label: str
    latency_ms: float
    peak_ram_mb: float | None
    tokens_generated: int | None
    created_at: datetime


class InvestigationDetail(InvestigationRead):
    """Full investigation view including report, sequential steps, and approval audit trail."""

    report: InvestigationReport
    steps: list[InvestigationStepRead] = Field(default_factory=list)
    approval_history: list[ApprovalRecordRead] = Field(default_factory=list)


class OllamaStatusResponse(BaseModel):
    """Local Ollama reachability, configured model, and last real inference timestamp."""

    base_url: str
    target_model: str
    reachable: bool
    model_available: bool
    available_models: list[str] = Field(default_factory=list)
    last_successful_inference_at: datetime | None = None
    last_inference_model: str | None = None
    error: str | None = None
