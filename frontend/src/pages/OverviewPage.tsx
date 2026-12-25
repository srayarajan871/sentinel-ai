import { useEffect, useState } from 'react';
import {
  Activity,
  AlertTriangle,
  ArrowUpRight,
  Database,
  RefreshCw,
  Search,
  ShieldAlert,
  Sparkles,
  X,
} from 'lucide-react';
import { api } from '../api';
import { Badge, SynthesisBadge, fmtCategory, fmtDate } from '../components/Badges';
import { SentinelCore } from '../components/SentinelCore';
import type {
  EmbeddingIndexStatus,
  HealthResponse,
  IncidentRead,
  InvestigationRead,
  LogEntryRead,
  LogStatsResponse,
  OllamaStatusResponse,
  SystemResourcesResponse,
} from '../types';

interface OverviewProps {
  health: HealthResponse | null;
  ollama: OllamaStatusResponse | null;
  indexStatus: EmbeddingIndexStatus | null;
  resources: SystemResourcesResponse | null;
  onRefreshRuntime: () => Promise<void>;
  onOpenIncidents: (preset?: { severity?: string; category?: string }) => void;
  onSelectInvestigation: (id: string) => void;
  onOpenIngestion: () => void;
}

interface OverviewData {
  txTotal: number;
  findingsTotal: number;
  docsTotal: number;
  incidentTotal: number;
  logStats: LogStatsResponse;
  incidents: IncidentRead[];
  investigations: InvestigationRead[];
}

export function OverviewPage({
  health,
  ollama,
  indexStatus,
  resources,
  onRefreshRuntime,
  onOpenIncidents,
  onSelectInvestigation,
  onOpenIngestion,
}: OverviewProps) {
  const [data, setData] = useState<OverviewData | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  // Telemetry event inspector state (opened from Telemetry Stream tile)
  const [showTelemetry, setShowTelemetry] = useState(false);
  const [logs, setLogs] = useState<LogEntryRead[]>([]);
  const [logsTotal, setLogsTotal] = useState(0);
  const [logsLoading, setLogsLoading] = useState(false);
  const [logLevel, setLogLevel] = useState('');
  const [corrQuery, setCorrQuery] = useState('');
  const [selectedLog, setSelectedLog] = useState<LogEntryRead | null>(null);

  const load = async (alsoRuntime = false) => {
    setLoading(true);
    setError(null);
    try {
      const [txPage, findingsPage, docsPage, logStats, incidentsPage, invPage] = await Promise.all([
        api.listTransactions({ limit: 1 }),
        api.listFindings({ limit: 1 }),
        api.listDocuments({ limit: 1 }),
        api.logStats(),
        api.listIncidents({ limit: 200 }),
        api.listInvestigations({ limit: 6 }),
        alsoRuntime ? onRefreshRuntime() : Promise.resolve(),
      ]);
      setData({
        txTotal: txPage.total,
        findingsTotal: findingsPage.total,
        docsTotal: docsPage.total,
        incidentTotal: incidentsPage.total,
        logStats,
        incidents: incidentsPage.items,
        investigations: invPage.items,
      });
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to reach Sentinel backend.');
    } finally {
      setLoading(false);
    }
  };

  const loadLogs = async (overrideLevel?: string, overrideCorr?: string) => {
    setLogsLoading(true);
    const lvl = overrideLevel !== undefined ? overrideLevel : logLevel;
    const corr = overrideCorr !== undefined ? overrideCorr : corrQuery;
    try {
      const resp = await api.listLogs({
        level: lvl || undefined,
        correlation_id: corr.trim() || undefined,
        limit: 25,
        offset: 0,
      });
      setLogs(resp.items);
      setLogsTotal(resp.total);
    } catch {
      // keep existing state cleanly
    } finally {
      setLogsLoading(false);
    }
  };

  useEffect(() => {
    void load();
  }, []);

  const toggleTelemetry = () => {
    const next = !showTelemetry;
    setShowTelemetry(next);
    if (next && logs.length === 0) {
      void loadLogs();
    }
  };

  if (loading && !data) {
    return (
      <div className="panel hud empty-state" style={{ marginTop: 40, padding: 60 }}>
        INITIALIZING SENTINEL CORE TELEMETRY…
      </div>
    );
  }
  if (error) {
    return (
      <div className="banner error">
        <AlertTriangle size={16} />
        <div>
          <strong>LINK LOST:</strong> {error}{' '}
          <button className="btn btn-sm" onClick={() => void load()} style={{ marginLeft: 8 }}>
            Reconnect
          </button>
        </div>
      </div>
    );
  }
  if (!data) return null;

  const totalInc = data.incidentTotal;
  const openInc = data.incidents.filter((i) => i.status === 'open').length;
  const awaitingInc = data.incidents.filter((i) => i.status === 'awaiting_approval').length;
  const closedInc = data.incidents.filter((i) => i.status === 'closed').length;

  const sevCounts: Record<string, number> = { CRITICAL: 0, HIGH: 0, MEDIUM: 0, LOW: 0 };
  const catCounts: Record<string, number> = {};
  for (const inc of data.incidents) {
    const s = inc.severity.toUpperCase();
    sevCounts[s] = (sevCounts[s] ?? 0) + 1;
    const c = inc.category ?? 'uncategorized';
    catCounts[c] = (catCounts[c] ?? 0) + 1;
  }

  const topCats = Object.entries(catCounts).sort((a, b) => b[1] - a[1]).slice(0, 6);
  const maxCat = Math.max(1, ...topCats.map((x) => x[1]));
  const errLogs = data.logStats.by_classification.error ?? 0;
  const warnLogs = data.logStats.by_classification.warning ?? 0;

  return (
    <div>
      {data.txTotal === 0 && totalInc === 0 && (
        <div className="banner info">
          <Database size={16} />
          <span>
            No telemetry detected. Run <code>scripts/seed_demo.py</code> or drop files in{' '}
            <button className="btn btn-sm" onClick={onOpenIngestion} style={{ marginLeft: 6 }}>
              Ingest
            </button>
          </span>
        </div>
      )}

      {/* 3-Column Orbital Command Stage */}
      <section className="orbital-stage">
        {/* LEFT RAIL — Live Clickable Incident Metrics & Severity Matrix */}
        <div className="orbital-rail">
          <button
            type="button"
            className="metric-block edge-rose clickable-block"
            onClick={() => onOpenIncidents({})}
            title="Click to inspect all incidents"
          >
            <div className="metric-k">
              <span>Active Incidents</span>
              <ShieldAlert size={13} color="#f43f5e" />
            </div>
            <div className="metric-v">{totalInc}</div>
            <div className="metric-meta">
              {openInc} open · {awaitingInc} pending · {closedInc} closed
            </div>
          </button>

          <div className="metric-block edge-cyan">
            <div className="metric-k">
              <span>Ledger Transactions</span>
              <Activity size={13} color="#22d3ee" />
            </div>
            <div className="metric-v">{data.txTotal.toLocaleString()}</div>
            <div className="metric-meta">{data.findingsTotal.toLocaleString()} rule anomalies flagged</div>
          </div>

          <div className="panel hud">
            <div className="panel-head" style={{ marginBottom: 10 }}>
              <h3 className="panel-title">Severity Spectrum</h3>
              <span className="micro">{totalInc} TOTAL</span>
            </div>
            <div className="stacked-bar" style={{ marginBottom: 12 }}>
              {(['CRITICAL', 'HIGH', 'MEDIUM', 'LOW'] as const).map((sev) => {
                const pct = totalInc ? (sevCounts[sev] / totalInc) * 100 : 0;
                if (pct === 0) return null;
                const color =
                  sev === 'CRITICAL' ? '#f43f5e' : sev === 'HIGH' ? '#f59e0b' : sev === 'MEDIUM' ? '#8b5cf6' : '#22d3ee';
                return <div key={sev} style={{ width: `${pct}%`, background: color }} />;
              })}
            </div>
            <div className="bar-list">
              {(['CRITICAL', 'HIGH', 'MEDIUM', 'LOW'] as const).map((sev) => (
                <button
                  type="button"
                  className="bar-row"
                  key={sev}
                  onClick={() => onOpenIncidents({ severity: sev })}
                  title={`Filter incidents by ${sev}`}
                  style={{
                    gridTemplateColumns: '76px minmax(0,1fr) 28px',
                    background: 'transparent',
                    border: 0,
                    padding: '2px 0',
                    cursor: 'pointer',
                    textAlign: 'left',
                  }}
                >
                  <span className="micro" style={{ fontSize: 9.5, color: 'var(--text-secondary)' }}>{sev}</span>
                  <div className="bar-track">
                    <div
                      className={`bar-fill ${sev.toLowerCase()}`}
                      style={{ width: `${totalInc ? (sevCounts[sev] / totalInc) * 100 : 0}%` }}
                    />
                  </div>
                  <span className="bar-val">{sevCounts[sev]}</span>
                </button>
              ))}
            </div>
          </div>
        </div>

        {/* CENTER STAGE — 3D Sentinel AI Core */}
        <div className="core-stage">
          <SentinelCore
            criticalCount={sevCounts.CRITICAL}
            openCount={openInc}
            totalIncidents={totalInc}
            ollamaReady={Boolean(ollama?.model_available)}
            onCoreClick={() => onOpenIncidents({})}
          />
          <div className="core-center-caption">
            <h1 className="core-status-headline">
              {sevCounts.CRITICAL > 0 ? 'Elevated Threat Posture' : 'Sentinel Nominal'}
            </h1>
            <p className="core-status-sub">
              {sevCounts.CRITICAL} CRITICAL · {data.logStats.total_logs.toLocaleString()} LOG EVENTS ·{' '}
              {data.docsTotal} RUNBOOKS
            </p>
            <div className="row-gap" style={{ justifyContent: 'center', marginTop: 14 }}>
              <button className="btn btn-primary btn-sm" onClick={() => onOpenIncidents({})}>
                <Sparkles size={12} /> Inspect Incidents
              </button>
              <button className="btn btn-sm" onClick={() => void load(true)} disabled={loading}>
                <RefreshCw size={12} /> Resync
              </button>
            </div>
          </div>
        </div>

        {/* RIGHT RAIL — Clickable Telemetry Stream & Genuine System Integrity */}
        <div className="orbital-rail">
          <button
            type="button"
            className="metric-block edge-amber clickable-block"
            onClick={toggleTelemetry}
            title="Click to inspect live telemetry logs"
          >
            <div className="metric-k">
              <span>Telemetry Stream</span>
              <AlertTriangle size={13} color="#f59e0b" />
            </div>
            <div className="metric-v">{data.logStats.total_logs.toLocaleString()}</div>
            <div className="metric-meta">
              {errLogs} error · {warnLogs} warning · {showTelemetry ? 'Hide logs' : 'Inspect logs'}
            </div>
          </button>

          <div className="metric-block edge-violet">
            <div className="metric-k">
              <span>Knowledge Archive</span>
              <Database size={13} color="#a78bfa" />
            </div>
            <div className="metric-v">{data.docsTotal}</div>
            <div className="metric-meta">
              {indexStatus?.index_built
                ? `Hybrid · ${indexStatus.indexed_chunks} vectors`
                : 'FTS5 BM25 active'}
            </div>
          </div>

          <div className="panel hud">
            <div className="panel-head" style={{ marginBottom: 10 }}>
              <h3 className="panel-title">System Integrity</h3>
              <span className={`pulse-dot anim ${health?.database_connected ? 'online' : 'rose'}`} />
            </div>
            <div className="stack-sm" style={{ gap: 7 }}>
              <div className="row-between">
                <span className="micro">SQLite WAL</span>
                <Badge
                  label={health?.database_connected ? 'ONLINE' : 'OFFLINE'}
                  variant={health?.database_connected ? 'ok' : 'critical'}
                />
              </div>
              <div className="row-between">
                <span className="micro">Model</span>
                <span className="mono" style={{ color: 'var(--text-bright)', fontSize: 11.5 }}>
                  {ollama?.target_model ?? 'qwen2.5:3b'}
                </span>
              </div>
              <div className="row-between">
                <span className="micro">Inference</span>
                <Badge
                  label={ollama?.model_available ? 'READY' : 'FALLBACK'}
                  variant={ollama?.model_available ? 'ok' : 'high'}
                />
              </div>
              <div className="row-between">
                <span className="micro">Last LLM Run</span>
                <span className="mono" style={{ color: 'var(--text-secondary)', fontSize: 11 }}>
                  {ollama?.last_successful_inference_at
                    ? fmtDate(ollama.last_successful_inference_at)
                    : 'None yet'}
                </span>
              </div>
              <div className="row-between">
                <span className="micro">Process RAM</span>
                <span className="mono" style={{ color: 'var(--cyan)' }}>
                  {resources?.process_rss_mb !== null && resources?.process_rss_mb !== undefined
                    ? `${resources.process_rss_mb} MB`
                    : '—'}
                </span>
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* Expandable Inline Telemetry Event Inspector (opened via Telemetry Stream card) */}
      {showTelemetry && (
        <section className="panel hud stack-sm" style={{ marginBottom: 18 }}>
          <div className="panel-head" style={{ marginBottom: 4 }}>
            <div>
              <h3 className="panel-title">Telemetry Event Inspector ({logsTotal.toLocaleString()})</h3>
              <p className="panel-sub">Filter live application logs by severity or correlation ID</p>
            </div>
            <button className="btn btn-sm" onClick={() => setShowTelemetry(false)}>
              <X size={12} /> Close
            </button>
          </div>

          <form
            className="toolbar"
            onSubmit={(e) => {
              e.preventDefault();
              void loadLogs();
            }}
          >
            <div className="chip-row">
              {['', 'CRITICAL', 'ERROR', 'WARNING', 'INFO'].map((lvl) => (
                <button
                  key={lvl || 'ALL'}
                  type="button"
                  className={`chip ${logLevel === lvl ? 'active' : ''}`}
                  onClick={() => {
                    setLogLevel(lvl);
                    void loadLogs(lvl, corrQuery);
                  }}
                >
                  {lvl || 'ALL'}
                </button>
              ))}
            </div>
            <div style={{ position: 'relative', flex: '1 1 200px', maxWidth: 280 }}>
              <Search size={13} style={{ position: 'absolute', left: 10, top: 10, color: 'var(--text-muted)' }} />
              <input
                className="input mono"
                style={{ width: '100%', paddingLeft: 30 }}
                placeholder="Filter CORR-* ID…"
                value={corrQuery}
                onChange={(e) => setCorrQuery(e.target.value)}
              />
            </div>
            <button className="btn btn-sm" type="submit">Filter</button>
          </form>

          {logsLoading ? (
            <div className="empty-state">LOADING TELEMETRY STREAM…</div>
          ) : logs.length === 0 ? (
            <div className="empty-state">NO LOG EVENTS MATCHED</div>
          ) : (
            <div style={{ border: '1px solid var(--line-subtle)', borderRadius: 4, maxHeight: 300, overflowY: 'auto' }}>
              {logs.map((l) => (
                <button
                  type="button"
                  key={l.id}
                  className={`log-row lvl-${l.level.toLowerCase()}`}
                  onClick={() => setSelectedLog(selectedLog?.id === l.id ? null : l)}
                  style={{ width: '100%', textAlign: 'left', background: 'transparent', borderRight: 0, borderTop: 0, cursor: 'pointer', color: 'inherit' }}
                >
                  <span className="mono" style={{ fontSize: 10.5, color: 'var(--text-muted)' }}>
                    {fmtDate(l.log_timestamp)}
                  </span>
                  <div><Badge label={l.level} /></div>
                  <span className="mono" style={{ fontSize: 11, color: 'var(--cyan)' }}>
                    {l.service ?? '—'}
                    {l.correlation_id && <div style={{ fontSize: 10, color: 'var(--text-muted)' }}>{l.correlation_id}</div>}
                  </span>
                  <div style={{ fontSize: 12 }}>
                    {l.error_code && <span className="badge neutral mono" style={{ marginRight: 6, fontSize: 9.5 }}>{l.error_code}</span>}
                    {l.message}
                  </div>
                </button>
              ))}
            </div>
          )}

          {selectedLog && (
            <div className="sub-box">
              <div className="row-between" style={{ marginBottom: 6 }}>
                <span className="mono" style={{ color: 'var(--cyan)' }}>
                  {selectedLog.log_ref_id ?? `LOG#${selectedLog.id}`} · tx={selectedLog.tx_id ?? '—'} · corp={selectedLog.corporate_id ?? '—'}
                </span>
                <span className="micro">{selectedLog.raw_format}</span>
              </div>
              <pre className="mono" style={{ margin: 0, fontSize: 11, color: 'var(--text-secondary)', overflowX: 'auto' }}>
                {JSON.stringify(selectedLog.metadata, null, 2)}
              </pre>
            </div>
          )}
        </section>
      )}

      {/* Bottom Intelligence Strip: Recent Investigations + Clickable Categories */}
      <section className="grid-split">
        <div className="panel hud">
          <div className="panel-head">
            <div>
              <h3 className="panel-title">Recent Investigations</h3>
              <p className="panel-sub">Select any dossier to inspect evidence, citations, and approval status</p>
            </div>
            <button className="btn btn-sm" onClick={() => onOpenIncidents({})}>
              Queue <ArrowUpRight size={12} />
            </button>
          </div>
          {data.investigations.length === 0 ? (
            <div className="empty-state">NO INVESTIGATIONS EXECUTED</div>
          ) : (
            <div className="table-wrap">
              <table className="table">
                <thead>
                  <tr>
                    <th>Dossier</th>
                    <th>Category</th>
                    <th>Mode</th>
                    <th>Confidence</th>
                    <th>Gate</th>
                    <th>Time</th>
                  </tr>
                </thead>
                <tbody>
                  {data.investigations.map((inv) => (
                    <tr
                      key={inv.investigation_id}
                      className="clickable"
                      onClick={() => onSelectInvestigation(inv.investigation_id)}
                    >
                      <td className="mono" style={{ color: 'var(--cyan)' }}>{inv.investigation_id}</td>
                      <td>{fmtCategory(inv.error_category)}</td>
                      <td><SynthesisBadge mode={inv.synthesis_mode} isMock={inv.is_mock} /></td>
                      <td className="mono tabular">
                        {(inv.confidence_score * 100).toFixed(0)}% · {inv.confidence_label}
                      </td>
                      <td><Badge label={inv.approval_status} /></td>
                      <td style={{ color: 'var(--text-muted)', fontSize: 11.5 }}>{fmtDate(inv.created_at)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>

        <div className="panel">
          <div className="panel-head">
            <div>
              <h3 className="panel-title">Top Incident Vectors</h3>
              <p className="panel-sub">Click any category to open filtered incidents</p>
            </div>
          </div>
          <div className="bar-list">
            {topCats.map(([cat, count]) => (
              <button
                type="button"
                className="bar-row"
                key={cat}
                onClick={() => onOpenIncidents({ category: cat === 'uncategorized' ? undefined : cat })}
                style={{
                  gridTemplateColumns: '165px minmax(0,1fr) 30px',
                  background: 'transparent',
                  border: 0,
                  padding: '2px 0',
                  cursor: 'pointer',
                  textAlign: 'left',
                }}
              >
                <span className="bar-label" title={fmtCategory(cat)}>{fmtCategory(cat)}</span>
                <div className="bar-track">
                  <div className="bar-fill" style={{ width: `${(count / maxCat) * 100}%` }} />
                </div>
                <span className="bar-val">{count}</span>
              </button>
            ))}
          </div>
        </div>
      </section>
    </div>
  );
}
