export interface PaginatedResponse<T> {
  items: T[];
  total: number;
  limit: number;
  offset: number;
}

export interface HealthResponse {
  status: string;
  app_name: string;
  environment: string;
  low_memory_mode: boolean;
  database_connected: boolean;
  fts5_available: boolean;
  phase: string;
}

export interface SystemResourcesResponse {
  low_memory_mode: boolean;
  psutil_available: boolean;
  process_rss_mb: number | null;
  process_vms_mb: number | null;
  system_total_mb: number | null;
  system_available_mb: number | null;
  system_percent: number | null;
}

export interface OllamaStatusResponse {
  base_url: string;
  target_model: string;
  reachable: boolean;
  model_available: boolean;
  available_models: string[];
  last_successful_inference_at: string | null;
  last_inference_model: string | null;
  error: string | null;
}

export interface EmbeddingIndexStatus {
  vector_backend: string;
  embedding_backend: string;
  embedding_model: string;
  index_built: boolean;
  indexed_chunks: number;
  embedding_dim: number;
  index_size_kb: number;
  model_currently_loaded: boolean;
}

export interface IngestionRunRead {
  id: number;
  source_type: string;
  filename: string;
  records_received: number;
  records_inserted: number;
  records_updated: number;
  duplicates_skipped: number;
  malformed_count: number;
  summary: Record<string, unknown>;
  created_at: string;
}

export interface IngestionErrorSample {
  row_number: number;
  reason: string;
  raw_tx_id?: string | null;
}

export interface TransactionRead {
  id: number;
  tx_id: string;
  corporate_id: string | null;
  legal_entity_code: string | null;
  account_id: string | null;
  amount: number | null;
  expected_amount: number | null;
  currency: string | null;
  status: string;
  error_code: string | null;
  correlation_id: string | null;
  downstream_service: string | null;
  tx_timestamp: string | null;
  source_row_number: number | null;
  ingestion_run_id: number | null;
}

export interface TransactionFindingRead {
  id: number;
  tx_id: string;
  corporate_id: string | null;
  rule_code: string;
  category: string;
  severity: 'LOW' | 'MEDIUM' | 'HIGH' | 'CRITICAL';
  message: string;
  details: Record<string, unknown>;
  source: string;
  ingestion_run_id: number | null;
  detected_at: string;
}

export interface TransactionDetail extends TransactionRead {
  payload: Record<string, unknown>;
  findings: TransactionFindingRead[];
}

export interface TransactionAnalysisSummary {
  transactions_analyzed: number;
  transactions_with_findings: number;
  total_findings: number;
  rule_engine_findings: number;
  preserved_ingestion_findings: number;
  by_rule_code: Record<string, number>;
  by_category: Record<string, number>;
  by_severity: Record<string, number>;
  duration_ms: number;
}

export interface LogEntryRead {
  id: number;
  log_ref_id: string | null;
  log_timestamp: string | null;
  level: string;
  classification: string;
  service: string | null;
  correlation_id: string | null;
  tx_id: string | null;
  corporate_id: string | null;
  error_code: string | null;
  message: string;
  raw_format: string;
  metadata: Record<string, unknown>;
  source_line_number: number | null;
  ingestion_run_id: number | null;
}

export interface LogStatsResponse {
  total_logs: number;
  by_level: Record<string, number>;
  by_classification: Record<string, number>;
  by_service: Record<string, number>;
  by_error_code: Record<string, number>;
  by_format: Record<string, number>;
}

export interface LogGroupSummary {
  correlation_id: string;
  event_count: number;
  error_count: number;
  warning_count: number;
  services: string[];
  error_codes: string[];
  tx_ids: string[];
  corporate_ids: string[];
  first_seen: string | null;
  last_seen: string | null;
}

export interface DocumentRead {
  doc_id: string;
  title: string;
  doc_type: string;
  service: string | null;
  file_path: string;
  content_hash: string;
  chunk_count: number;
  ingested_at: string;
}

export interface DocumentChunkRead {
  chunk_id: string;
  doc_id: string;
  chunk_index: number;
  content: string;
  token_estimate: number;
  metadata: Record<string, unknown>;
}

export interface DocumentDetail extends DocumentRead {
  chunks: DocumentChunkRead[];
}

export interface SearchResultItem {
  rank: number;
  doc_id: string;
  chunk_id: string;
  title: string;
  service: string | null;
  doc_type: string | null;
  score: number;
  retrieval_method: string;
  snippet: string;
  content: string;
}

export interface DocumentSearchResponse {
  query: string;
  mode: 'fts' | 'semantic' | 'hybrid';
  effective_mode: 'fts' | 'semantic' | 'hybrid';
  top_k: number;
  total_results: number;
  latency_ms: number;
  degraded_reason: string | null;
  results: SearchResultItem[];
}

export interface IncidentRead {
  incident_id: string;
  title: string;
  query: string;
  category: string | null;
  primary_corporate_id: string | null;
  primary_service: string | null;
  severity: string;
  status: string;
  scope: Record<string, unknown>;
  created_at: string;
}

export interface IncidentDetectResponse {
  incidents_created: number;
  incidents_skipped_existing: number;
  incidents: IncidentRead[];
}

export interface SimulateIncidentResponse {
  incident: IncidentRead;
  tx_ids: string[];
  correlation_ids: string[];
  failure_logs_emitted: number;
  noise_logs_emitted: number;
  hidden_error_code_omitted_from_tx: boolean;
  operator_check_only_fault_key: string;
}

export interface VerificationMatrixRow {
  suite: string;
  engine: string;
  status: string;
  detail: string;
}

export interface BenchmarksResponse {
  phase1_profile: {
    dataset: { unique_transactions_inserted: number; duplicates_skipped: number; sqlite_db_size_kb: number };
    timings_ms: { total_csv_ingestion_ms: number; deterministic_analysis_ms: number };
    memory_mb: { peak_observed_rss_mb: number | null };
  } | null;
  phase2_profile: {
    dataset: { total_logs: number; sqlite_db_size_kb: number };
    timings_ms: { log_ingestion_1000_ms: number; stats_groups_and_correlation_ms: number };
    memory_mb: { peak_observed_rss_mb: number | null };
  } | null;
  phase3_retrieval: {
    documents: { documents_indexed: number; ingest_time_ms: number; sqlite_fts_db_size_kb: number };
    memory_mb: { peak_observed_rss_mb: number | null };
    retrieval_evaluation: {
      scenario_count: number;
      modes: Record<
        string,
        {
          mrr: number;
          avg_latency_ms: number;
          metrics_by_k: Record<string, { precision: number; recall: number }>;
        }
      >;
    };
  } | null;
  phase4_investigation: {
    scenario_count: number;
    completion_rate: number;
    classification: { accuracy: number; macro_precision: number; macro_recall: number; macro_f1: number };
    evidence_attribution: {
      avg_tx_id_recall: number;
      avg_log_ref_recall: number;
      avg_doc_id_recall: number;
      ungrounded_citations_stripped: number;
      unsupported_claim_rate: number;
    };
    performance: { avg_investigation_latency_ms: number; peak_rss_mb: number };
    per_scenario: {
      scenario_id: string;
      expected_category: string;
      predicted_category: string;
      correct: boolean;
      confidence_score: number;
      tx_recall: number;
      log_recall: number;
      doc_recall: number;
      synthesis_mode: string;
      latency_ms: number;
    }[];
  } | null;
  phase5_ollama: {
    model_name: string;
    num_ctx: number;
    blind_scenarios_tested: number;
    ollama_llm_succeeded: number;
    deterministic_accuracy: number;
    llm_pipeline_accuracy: number;
    avg_deterministic_latency_ms: number;
    avg_ollama_latency_ms: number;
    avg_tokens_generated: number;
    approx_tokens_per_sec: number;
    ungrounded_citations_stripped: number;
    python_peak_rss_mb: number;
    note: string;
    results: {
      fault_key: string;
      incident_id: string;
      det_category: string;
      det_latency_ms: number;
      llm_category: string;
      llm_synthesis_mode: string;
      llm_latency_ms: number;
      llm_tokens_generated: number;
      ungrounded_citations_stripped: number;
      llm_summary_excerpt: string;
    }[];
  } | null;
  verification_matrix: VerificationMatrixRow[];
  methodology_note: string;
}

export interface ToolCallTrace {
  tool_name: string;
  arguments: Record<string, unknown>;
  result_count: number;
  duration_ms: number;
}

export interface TransactionEvidenceItem {
  tx_id: string;
  corporate_id: string | null;
  legal_entity_code: string | null;
  account_id: string | null;
  amount: number | null;
  currency: string | null;
  status: string;
  error_code: string | null;
  correlation_id: string | null;
  downstream_service: string | null;
  finding_codes: string[];
  finding_messages: string[];
}

export interface LogEvidenceItem {
  log_ref_id: string | null;
  log_timestamp: string | null;
  level: string;
  service: string | null;
  correlation_id: string | null;
  tx_id: string | null;
  error_code: string | null;
  message: string;
}

export interface DocEvidenceItem {
  doc_id: string;
  chunk_id: string;
  title: string;
  service: string | null;
  score: number;
  retrieval_method: string;
  snippet: string;
}

export interface ConfidenceAssessment {
  score: number;
  label: 'LOW' | 'MEDIUM' | 'HIGH';
  deterministic_rule_strength: number;
  log_correlation_coverage: number;
  doc_support_score: number;
  weights: Record<string, number>;
  interpretation: string;
}

export interface CorrectiveAction {
  action_id: string;
  title: string;
  description: string;
  priority: 'LOW' | 'MEDIUM' | 'HIGH' | 'CRITICAL';
  execution_mode: 'manual_approval_required';
  supporting_doc_ids: string[];
}

export interface InvestigationReport {
  incident_id: string | null;
  investigation_id: string;
  query: string;
  summary: string;
  affected_transaction_ids: string[];
  error_category: string;
  probable_root_cause: string;
  insufficient_evidence: boolean;
  transaction_evidence: TransactionEvidenceItem[];
  application_log_evidence: LogEvidenceItem[];
  documentation_references: DocEvidenceItem[];
  alternative_explanations: string[];
  recommended_corrective_actions: CorrectiveAction[];
  confidence: ConfidenceAssessment;
  approval_status: 'pending_approval' | 'approved' | 'rejected';
  synthesis_mode: 'ollama_llm' | 'deterministic_fallback' | 'mock_llm';
  model_name: string | null;
  is_mock: boolean;
  fallback_reason: string | null;
  tokens_generated: number | null;
  ungrounded_citations_stripped: number;
}

export interface InvestigationStepRead {
  step_order: number;
  agent_name: string;
  state_transition: string;
  tool_calls: ToolCallTrace[];
  output: Record<string, unknown>;
  duration_ms: number;
  status: string;
}

export interface ApprovalRecordRead {
  id: number;
  investigation_id: string;
  decision: 'approved' | 'rejected';
  reviewer: string;
  feedback: string;
  created_at: string;
}

export interface InvestigationRead {
  investigation_id: string;
  incident_id: string | null;
  query: string;
  synthesis_mode: string;
  model_name: string | null;
  is_mock: boolean;
  state: string;
  error_category: string;
  approval_status: string;
  confidence_score: number;
  confidence_label: string;
  latency_ms: number;
  peak_ram_mb: number | null;
  tokens_generated: number | null;
  created_at: string;
}

export interface InvestigationDetail extends InvestigationRead {
  report: InvestigationReport;
  steps: InvestigationStepRead[];
  approval_history: ApprovalRecordRead[];
}

export interface GenericIngestionResponse {
  ingestion_run: IngestionRunRead;
  error_samples?: IngestionErrorSample[];
  error_samples_truncated?: boolean;
  duplicate_findings_recorded?: number;
  format_breakdown?: Record<string, number>;
  documents_indexed?: string[];
  total_chunks_created?: number;
  errors?: string[];
}
