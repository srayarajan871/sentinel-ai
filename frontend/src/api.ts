import type {
  ApprovalRecordRead,
  BenchmarksResponse,
  DocumentDetail,
  DocumentRead,
  DocumentSearchResponse,
  EmbeddingIndexStatus,
  GenericIngestionResponse,
  HealthResponse,
  IncidentDetectResponse,
  IncidentRead,
  IngestionRunRead,
  InvestigationDetail,
  InvestigationRead,
  InvestigationReport,
  LogEntryRead,
  LogGroupSummary,
  LogStatsResponse,
  OllamaStatusResponse,
  PaginatedResponse,
  SimulateIncidentResponse,
  SystemResourcesResponse,
  TransactionAnalysisSummary,
  TransactionDetail,
  TransactionFindingRead,
  TransactionRead,
} from './types';

const API_BASE = '/api/v1';

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API_BASE}${path}`, init);
  if (!response.ok) {
    let detail = `Request failed (${response.status})`;
    try {
      const body = await response.json();
      if (body && typeof body.detail === 'string') {
        detail = body.detail;
      }
    } catch {
      // keep default status text
    }
    throw new Error(detail);
  }
  return (await response.json()) as T;
}

function qs(params: Record<string, string | number | undefined | null>): string {
  const sp = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => {
    if (v !== undefined && v !== null && String(v).trim() !== '') {
      sp.set(k, String(v));
    }
  });
  const encoded = sp.toString();
  return encoded ? `?${encoded}` : '';
}

export const api = {
  health: () => request<HealthResponse>('/health'),
  resources: () => request<SystemResourcesResponse>('/system/resources'),
  ollamaStatus: () => request<OllamaStatusResponse>('/investigations/ollama/status'),
  indexStatus: () => request<EmbeddingIndexStatus>('/documents/index/status'),

  listTransactions: (params: {
    corporate_id?: string;
    status?: string;
    error_code?: string;
    limit?: number;
    offset?: number;
  }) => request<PaginatedResponse<TransactionRead>>(`/transactions${qs(params)}`),

  getTransaction: (txId: string) => request<TransactionDetail>(`/transactions/${encodeURIComponent(txId)}`),

  analyzeTransactions: () =>
    request<TransactionAnalysisSummary>('/transactions/analyze', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({}),
    }),

  listFindings: (params: { rule_code?: string; severity?: string; limit?: number; offset?: number }) =>
    request<PaginatedResponse<TransactionFindingRead>>(`/transactions/findings${qs(params)}`),

  listLogs: (params: {
    level?: string;
    classification?: string;
    service?: string;
    raw_format?: string;
    correlation_id?: string;
    limit?: number;
    offset?: number;
  }) => request<PaginatedResponse<LogEntryRead>>(`/logs${qs(params)}`),

  logStats: () => request<LogStatsResponse>('/logs/stats'),
  logGroups: (limit = 20) => request<LogGroupSummary[]>(`/logs/groups${qs({ limit, min_events: 1 })}`),

  listDocuments: (params: { limit?: number; offset?: number; service?: string } = {}) =>
    request<PaginatedResponse<DocumentRead>>(`/documents${qs(params)}`),

  getDocument: (docId: string) => request<DocumentDetail>(`/documents/${encodeURIComponent(docId)}`),

  searchDocuments: (q: string, mode: 'fts' | 'semantic' | 'hybrid' = 'fts', top_k = 5) =>
    request<DocumentSearchResponse>(`/documents/search${qs({ q, mode, top_k })}`),

  listIncidents: (params: {
    status?: string;
    category?: string;
    corporate_id?: string;
    severity?: string;
    limit?: number;
    offset?: number;
  } = {}) => request<PaginatedResponse<IncidentRead>>(`/incidents${qs(params)}`),

  detectIncidents: () => request<IncidentDetectResponse>('/incidents/detect', { method: 'POST' }),

  simulateIncident: (payload: { scenario_key?: string; corporate_id?: string; tx_count?: number; noise_logs?: number } = {}) =>
    request<SimulateIncidentResponse>('/incidents/simulate', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  createIncident: (payload: {
    title: string;
    query: string;
    primary_corporate_id?: string;
    severity: 'LOW' | 'MEDIUM' | 'HIGH' | 'CRITICAL';
  }) =>
    request<IncidentRead>('/incidents', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  listInvestigations: (params: { limit?: number; offset?: number; approval_status?: string } = {}) =>
    request<PaginatedResponse<InvestigationRead>>(`/investigations${qs(params)}`),

  getInvestigation: (id: string) =>
    request<InvestigationDetail>(`/investigations/${encodeURIComponent(id)}`),

  runInvestigation: (payload: {
    query: string;
    incident_id?: string | null;
    corporate_id?: string | null;
    use_llm?: boolean;
    top_k_docs?: number;
  }) =>
    request<InvestigationReport>('/investigations/run', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  submitDecision: (
    investigationId: string,
    payload: { decision: 'approved' | 'rejected'; reviewer: string; feedback: string }
  ) =>
    request<ApprovalRecordRead>(`/investigations/${encodeURIComponent(investigationId)}/decision`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  listIngestionRuns: (limit = 25) =>
    request<PaginatedResponse<IngestionRunRead>>(`/ingest/runs${qs({ limit })}`),

  benchmarks: () => request<BenchmarksResponse>('/evaluation/benchmarks'),

  uploadFile: (endpoint: string, file: File, extraQuery?: Record<string, string>) => {
    const fd = new FormData();
    fd.append('file', file);
    return request<GenericIngestionResponse>(`${endpoint}${extraQuery ? qs(extraQuery) : ''}`, {
      method: 'POST',
      body: fd,
    });
  },
};
