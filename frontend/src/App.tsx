import { useEffect, useState } from 'react';
import {
  BarChart3,
  Cpu,
  FileSearch,
  Hexagon,
  Radar,
  ShieldAlert,
  Upload,
} from 'lucide-react';
import { api } from './api';
import { EvaluationPage } from './pages/EvaluationPage';
import { IncidentsPage } from './pages/IncidentsPage';
import { IngestionPage } from './pages/IngestionPage';
import { InvestigationDetailPage } from './pages/InvestigationDetailPage';
import { InvestigationsListPage } from './pages/InvestigationsListPage';
import { OverviewPage } from './pages/OverviewPage';
import type {
  EmbeddingIndexStatus,
  HealthResponse,
  OllamaStatusResponse,
  SystemResourcesResponse,
} from './types';

type Page =
  | 'overview'
  | 'incidents'
  | 'investigations'
  | 'investigation_detail'
  | 'evaluation'
  | 'ingestion';

export function App() {
  const [page, setPage] = useState<Page>('overview');
  const [activeInvId, setActiveInvId] = useState<string | null>(null);
  const [incidentFilter, setIncidentFilter] = useState<{ severity?: string; category?: string }>({});
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [ollama, setOllama] = useState<OllamaStatusResponse | null>(null);
  const [indexStatus, setIndexStatus] = useState<EmbeddingIndexStatus | null>(null);
  const [resources, setResources] = useState<SystemResourcesResponse | null>(null);

  const refreshRuntimeStatus = async () => {
    const [h, o, i, r] = await Promise.allSettled([
      api.health(),
      api.ollamaStatus(),
      api.indexStatus(),
      api.resources(),
    ]);
    if (h.status === 'fulfilled') setHealth(h.value);
    if (o.status === 'fulfilled') setOllama(o.value);
    if (i.status === 'fulfilled') setIndexStatus(i.value);
    if (r.status === 'fulfilled') setResources(r.value);
  };

  useEffect(() => {
    void refreshRuntimeStatus();
  }, []);

  const openInvestigation = (id: string) => {
    setActiveInvId(id);
    setPage('investigation_detail');
  };

  const openIncidentsFiltered = (preset: { severity?: string; category?: string } = {}) => {
    setIncidentFilter(preset);
    setPage('incidents');
  };

  const navItems: { id: Page; label: string; icon: typeof Radar }[] = [
    { id: 'overview', label: 'Core', icon: Radar },
    { id: 'incidents', label: 'Incidents', icon: ShieldAlert },
    { id: 'investigations', label: 'Investigate', icon: FileSearch },
    { id: 'evaluation', label: 'Eval', icon: BarChart3 },
    { id: 'ingestion', label: 'Ingest', icon: Upload },
  ];

  return (
    <div className="cmd-shell">
      <header className="cmd-dock-wrap">
        <div className="cmd-dock">
          <button className="dock-brand" onClick={() => setPage('overview')}>
            <div className="hex-emblem">
              <Hexagon size={17} strokeWidth={2} />
            </div>
            <div style={{ textAlign: 'left' }}>
              <span className="dock-wordmark">SENTINEL</span>
              <span className="dock-sub">AI Command</span>
            </div>
          </button>

          <nav className="dock-nav" aria-label="Primary">
            {navItems.map(({ id, label, icon: Icon }) => {
              const isActive =
                page === id || (id === 'investigations' && page === 'investigation_detail');
              return (
                <button
                  key={id}
                  className={`dock-tab ${isActive ? 'active' : ''}`}
                  onClick={() => setPage(id)}
                >
                  <Icon size={13} />
                  <span>{label}</span>
                </button>
              );
            })}
          </nav>

          <div className="dock-telemetry">
            <span className="signal-chip" title="FastAPI / SQLite status">
              <span className={`pulse-dot anim ${health?.database_connected ? 'online' : 'rose'}`} />
              <span>{health?.database_connected ? 'DB:LIVE' : 'DB:ERR'}</span>
            </span>
            <span className="signal-chip" title="Retrieval mode">
              <span className="pulse-dot cyan" />
              <span>{indexStatus?.index_built ? 'HYBRID' : 'FTS5'}</span>
            </span>
            <span className="signal-chip" title={ollama?.model_available ? `Ollama ${ollama.target_model}` : 'Deterministic fallback'}>
              <span className={`pulse-dot ${ollama?.model_available ? 'online' : 'amber'}`} />
              <span>{ollama?.model_available ? 'LLM:3B' : 'LLM:FALLBACK'}</span>
            </span>
            <span className="signal-chip">
              <Cpu size={11} color="#22d3ee" />
              <span className="tabular">
                {resources?.process_rss_mb !== null && resources?.process_rss_mb !== undefined
                  ? `${resources.process_rss_mb}M`
                  : '—'}
              </span>
            </span>
          </div>
        </div>
      </header>

      <main className="cmd-main">
        {page === 'overview' && (
          <OverviewPage
            health={health}
            ollama={ollama}
            indexStatus={indexStatus}
            resources={resources}
            onRefreshRuntime={refreshRuntimeStatus}
            onOpenIncidents={openIncidentsFiltered}
            onSelectInvestigation={openInvestigation}
            onOpenIngestion={() => setPage('ingestion')}
          />
        )}
        {page === 'incidents' && (
          <IncidentsPage
            initialSeverity={incidentFilter.severity}
            initialCategory={incidentFilter.category}
            ollamaModel={ollama?.model_available ? ollama.target_model : null}
            onInvestigationCreated={openInvestigation}
          />
        )}
        {page === 'investigations' && (
          <InvestigationsListPage
            ollamaModel={ollama?.model_available ? ollama.target_model : null}
            onSelectInvestigation={openInvestigation}
          />
        )}
        {page === 'investigation_detail' && activeInvId && (
          <InvestigationDetailPage
            investigationId={activeInvId}
            onBack={() => setPage('investigations')}
          />
        )}
        {page === 'evaluation' && <EvaluationPage />}
        {page === 'ingestion' && <IngestionPage />}
      </main>

      <footer className="cmd-footer">
        <div className="row-gap">
          <span>SYS // SENTINEL-AI v0.6</span>
          <span>·</span>
          <span>SQLITE-WAL + FTS5</span>
          <span>·</span>
          <span>{health?.low_memory_mode ? 'LOW_MEMORY_MODE=TRUE (8GB TARGET)' : 'STANDARD_MEMORY'}</span>
        </div>
        <div className="row-gap">
          <span>APPROVAL_GATE: MANUAL_ONLY</span>
          <span>·</span>
          <span style={{ color: 'var(--cyan)' }}>
            {page.replace('_', ' ').toUpperCase()}
          </span>
        </div>
      </footer>
    </div>
  );
}
