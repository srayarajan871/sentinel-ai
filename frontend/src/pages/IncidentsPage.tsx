import { useEffect, useMemo, useState } from 'react';
import { AlertTriangle, Play, Plus, Radar, Search, X, Zap } from 'lucide-react';
import { api } from '../api';
import { Badge, fmtCategory, fmtDate } from '../components/Badges';
import type { IncidentRead, SimulateIncidentResponse } from '../types';

interface IncidentsPageProps {
  initialSeverity?: string;
  initialCategory?: string;
  ollamaModel?: string | null;
  onInvestigationCreated: (investigationId: string) => void;
}

export function IncidentsPage({
  initialSeverity = '',
  initialCategory = '',
  ollamaModel = null,
  onInvestigationCreated,
}: IncidentsPageProps) {
  const [items, setItems] = useState<IncidentRead[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [detecting, setDetecting] = useState(false);
  const [simulating, setSimulating] = useState(false);
  const [simResult, setSimResult] = useState<SimulateIncidentResponse | null>(null);
  const [selected, setSelected] = useState<IncidentRead | null>(null);

  const [search, setSearch] = useState('');
  const [statusFilter, setStatusFilter] = useState('');
  const [severityFilter, setSeverityFilter] = useState(initialSeverity);
  const [categoryFilter, setCategoryFilter] = useState(initialCategory);

  useEffect(() => {
    setSeverityFilter(initialSeverity ?? '');
    setCategoryFilter(initialCategory ?? '');
  }, [initialSeverity, initialCategory]);

  const [showCreate, setShowCreate] = useState(false);
  const [newTitle, setNewTitle] = useState('');
  const [newQuery, setNewQuery] = useState('');
  const [newCorp, setNewCorp] = useState('CORP102');
  const [newSev, setNewSev] = useState<'LOW' | 'MEDIUM' | 'HIGH' | 'CRITICAL'>('HIGH');

  const load = async () => {
    setLoading(true);
    setError(null);
    try {
      const resp = await api.listIncidents({ limit: 200 });
      setItems(resp.items);
      setTotal(resp.total);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load incidents.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void load();
  }, []);

  const categories = useMemo(
    () => Array.from(new Set(items.map((i) => i.category).filter((x): x is string => Boolean(x)))).sort(),
    [items]
  );

  const sevCounts = useMemo(() => {
    const c = { CRITICAL: 0, HIGH: 0, MEDIUM: 0, LOW: 0 };
    items.forEach((i) => {
      const s = i.severity.toUpperCase() as keyof typeof c;
      if (s in c) c[s] += 1;
    });
    return c;
  }, [items]);

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return items.filter((i) => {
      if (statusFilter && i.status !== statusFilter) return false;
      if (severityFilter && i.severity.toUpperCase() !== severityFilter) return false;
      if (categoryFilter && i.category !== categoryFilter) return false;
      if (!q) return true;
      return (
        i.incident_id.toLowerCase().includes(q) ||
        i.title.toLowerCase().includes(q) ||
        (i.primary_corporate_id ?? '').toLowerCase().includes(q) ||
        (i.primary_service ?? '').toLowerCase().includes(q) ||
        (i.category ?? '').toLowerCase().includes(q)
      );
    });
  }, [items, search, statusFilter, severityFilter, categoryFilter]);

  const handleDetect = async () => {
    setDetecting(true);
    setError(null);
    setNotice(null);
    try {
      const res = await api.detectIncidents();
      setNotice(`SCAN COMPLETE // ${res.incidents_created} new incident(s), ${res.incidents_skipped_existing} existing.`);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Incident detection failed.');
    } finally {
      setDetecting(false);
    }
  };

  const handleSimulate = async () => {
    setSimulating(true);
    setError(null);
    setNotice(null);
    try {
      const res = await api.simulateIncident({ tx_count: 4, noise_logs: 18 });
      setSimResult(res);
      setSelected(res.incident);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Live outage simulation failed.');
    } finally {
      setSimulating(false);
    }
  };

  const handleInvestigate = async (inc: IncidentRead) => {
    setBusyId(inc.incident_id);
    setError(null);
    try {
      const report = await api.runInvestigation({
        incident_id: inc.incident_id,
        query: inc.query,
        corporate_id: inc.primary_corporate_id,
        use_llm: true,
        top_k_docs: 3,
      });
      onInvestigationCreated(report.investigation_id);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to execute investigation.');
      setBusyId(null);
    }
  };

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    try {
      await api.createIncident({
        title: newTitle.trim(),
        query: newQuery.trim(),
        primary_corporate_id: newCorp.trim() || undefined,
        severity: newSev,
      });
      setShowCreate(false);
      setNewTitle('');
      setNewQuery('');
      setNotice('Manual incident registered.');
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to create incident.');
    }
  };

  const sevEdge = (sev: string) => {
    const s = sev.toUpperCase();
    if (s === 'CRITICAL') return '2px solid #f43f5e';
    if (s === 'HIGH') return '2px solid #f59e0b';
    if (s === 'MEDIUM') return '2px solid #8b5cf6';
    return '2px solid #22d3ee';
  };

  return (
    <div className="stack-md">
      <div className="page-header">
        <div>
          <span className="micro">THREAT MATRIX // INCIDENT EXPLORER</span>
          <h1 className="page-title">Active Incident Queue</h1>
          <p className="page-desc">Deterministic grouping across corporate IDs, rule findings, and service error codes.</p>
        </div>
        <div className="row-gap">
          <button className="btn" onClick={() => void handleSimulate()} disabled={simulating}>
            <Zap size={13} color="#f59e0b" /> {simulating ? 'Emitting Outage…' : 'Simulate Live Outage'}
          </button>
          <button className="btn" onClick={() => setShowCreate((v) => !v)}>
            <Plus size={13} /> Manual Entry
          </button>
          <button className="btn btn-primary" onClick={() => void handleDetect()} disabled={detecting}>
            <Radar size={13} /> {detecting ? 'Scanning…' : 'Scan & Detect'}
          </button>
        </div>
      </div>

      {error && (
        <div className="banner error">
          <AlertTriangle size={15} />
          <span>{error}</span>
        </div>
      )}
      {notice && <div className="banner ok">{notice}</div>}
      {busyId && (
        <div className="banner info">
          <Radar size={15} />
          <div>
            <strong>INVESTIGATING {busyId}:</strong>{' '}
            <span className="mono">
              01 Triage → 02 Evidence (SQL + Logs + FTS5) → 03 Synthesis (
              {ollamaModel ? `Ollama ${ollamaModel}` : 'Deterministic Fallback'})
            </span>
          </div>
        </div>
      )}
      {simResult && (
        <div className="banner info" style={{ justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap' }}>
          <div className="row-gap">
            <Zap size={15} color="#22d3ee" />
            <span>
              <strong>LIVE OUTAGE EMITTED:</strong>{' '}
              <span className="mono">{simResult.incident.incident_id}</span> —{' '}
              {simResult.tx_ids.length} blind FAILED tx (no <code>error_code</code>),{' '}
              {simResult.failure_logs_emitted} microservice logs + {simResult.noise_logs_emitted} noise logs auto-written.
              Incident category is hidden — Sentinel must discover it!
            </span>
          </div>
          <button
            className="btn btn-primary btn-sm"
            disabled={busyId !== null}
            onClick={() => void handleInvestigate(simResult.incident)}
          >
            <Play size={11} /> {busyId === simResult.incident.incident_id ? 'Investigating…' : 'Investigate Blind'}
          </button>
        </div>
      )}

      {/* Visual Threat Severity Spectrum Strip */}
      <div className="grid-4">
        {(['CRITICAL', 'HIGH', 'MEDIUM', 'LOW'] as const).map((sev) => {
          const active = severityFilter === sev;
          const edge = sev === 'CRITICAL' ? 'edge-rose' : sev === 'HIGH' ? 'edge-amber' : sev === 'MEDIUM' ? 'edge-violet' : 'edge-cyan';
          return (
            <button
              key={sev}
              onClick={() => setSeverityFilter(active ? '' : sev)}
              className={`metric-block ${edge}`}
              style={{
                textAlign: 'left',
                cursor: 'pointer',
                borderColor: active ? 'var(--cyan)' : undefined,
                boxShadow: active ? '0 0 18px rgba(34,211,238,0.18)' : undefined,
              }}
            >
              <div className="metric-k">
                <span>{sev}</span>
                {active && <span style={{ color: 'var(--cyan)' }}>FILTER</span>}
              </div>
              <div className="metric-v">{sevCounts[sev]}</div>
              <div className="bar-track" style={{ marginTop: 8 }}>
                <div
                  className={`bar-fill ${sev.toLowerCase()}`}
                  style={{ width: `${total ? (sevCounts[sev] / total) * 100 : 0}%` }}
                />
              </div>
            </button>
          );
        })}
      </div>

      {showCreate && (
        <form onSubmit={(e) => void handleCreate(e)} className="panel hud stack-sm">
          <div className="panel-head" style={{ marginBottom: 4 }}>
            <h3 className="panel-title">Register Manual Incident</h3>
            <button type="button" className="btn btn-sm" onClick={() => setShowCreate(false)}>
              <X size={12} />
            </button>
          </div>
          <div className="grid-2">
            <input className="input" placeholder="Incident title" value={newTitle} onChange={(e) => setNewTitle(e.target.value)} required minLength={3} />
            <div className="row-gap">
              <input className="input" placeholder="Corporate ID" value={newCorp} onChange={(e) => setNewCorp(e.target.value)} style={{ flex: 1 }} />
              <select className="select" value={newSev} onChange={(e) => setNewSev(e.target.value as typeof newSev)}>
                <option value="CRITICAL">CRITICAL</option>
                <option value="HIGH">HIGH</option>
                <option value="MEDIUM">MEDIUM</option>
                <option value="LOW">LOW</option>
              </select>
            </div>
          </div>
          <textarea className="textarea" placeholder="Investigation prompt…" value={newQuery} onChange={(e) => setNewQuery(e.target.value)} required minLength={5} />
          <div className="row-gap">
            <button className="btn btn-primary btn-sm" type="submit">Commit Incident</button>
          </div>
        </form>
      )}

      {/* Split Tactical Table + Detail Drawer */}
      <div className={selected ? 'grid-split' : ''}>
        <div className="panel">
          <div className="toolbar">
            <div style={{ position: 'relative', flex: '1 1 260px' }}>
              <Search size={13} style={{ position: 'absolute', left: 10, top: 10, color: 'var(--text-muted)' }} />
              <input
                className="input"
                style={{ width: '100%', paddingLeft: 30 }}
                placeholder="Search ID, title, CORP*, service…"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
              />
            </div>
            <select className="select" value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)}>
              <option value="">All Status</option>
              <option value="open">Open</option>
              <option value="awaiting_approval">Awaiting Approval</option>
              <option value="closed">Closed</option>
            </select>
            <select className="select" value={categoryFilter} onChange={(e) => setCategoryFilter(e.target.value)}>
              <option value="">All Categories</option>
              {categories.map((c) => (
                <option key={c} value={c}>{fmtCategory(c)}</option>
              ))}
            </select>
            <span className="micro" style={{ marginLeft: 'auto' }}>{filtered.length} / {total}</span>
          </div>

          {loading ? (
            <div className="empty-state">LOADING INCIDENT MATRIX…</div>
          ) : filtered.length === 0 ? (
            <div className="empty-state">NO INCIDENTS MATCH FILTERS</div>
          ) : (
            <div className="table-wrap">
              <table className="table">
                <thead>
                  <tr>
                    <th>ID</th>
                    <th>Incident</th>
                    <th>Corp</th>
                    <th>Severity</th>
                    <th>Status</th>
                    <th style={{ textAlign: 'right' }}>Dispatch</th>
                  </tr>
                </thead>
                <tbody>
                  {filtered.map((inc) => (
                    <tr
                      key={inc.incident_id}
                      className={`clickable ${selected?.incident_id === inc.incident_id ? 'selected' : ''}`}
                      style={{ borderLeft: sevEdge(inc.severity) }}
                      onClick={() => setSelected(inc)}
                    >
                      <td className="mono" style={{ color: 'var(--cyan)' }}>{inc.incident_id}</td>
                      <td>
                        <div style={{ fontWeight: 500, color: 'var(--text-bright)' }}>{inc.title}</div>
                        <div className="mono" style={{ fontSize: 10.5, color: 'var(--text-muted)' }}>
                          {fmtCategory(inc.category)} · {inc.primary_service ?? 'multi-service'}
                        </div>
                      </td>
                      <td className="mono">{inc.primary_corporate_id ?? '—'}</td>
                      <td><Badge label={inc.severity} /></td>
                      <td><Badge label={inc.status} /></td>
                      <td style={{ textAlign: 'right' }}>
                        <button
                          className="btn btn-primary btn-sm"
                          disabled={busyId !== null}
                          onClick={(e) => {
                            e.stopPropagation();
                            void handleInvestigate(inc);
                          }}
                        >
                          <Play size={11} /> {busyId === inc.incident_id ? 'Running…' : 'Investigate'}
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>

        {selected && (
          <div className="panel hud stack-sm">
            <div className="panel-head" style={{ marginBottom: 4 }}>
              <div>
                <span className="micro">{selected.incident_id}</span>
                <h3 className="panel-title" style={{ marginTop: 2 }}>{selected.title}</h3>
              </div>
              <button className="btn btn-sm" onClick={() => setSelected(null)}>
                <X size={12} />
              </button>
            </div>
            <div className="row-gap">
              <Badge label={selected.severity} />
              <Badge label={selected.status} />
              {selected.primary_corporate_id && <span className="badge info mono">{selected.primary_corporate_id}</span>}
            </div>
            <div className="sub-box">
              <div className="micro" style={{ marginBottom: 4 }}>Investigation Prompt</div>
              <div style={{ fontSize: 13, color: 'var(--text)' }}>{selected.query}</div>
            </div>
            <div className="row-between mono" style={{ fontSize: 11, color: 'var(--text-muted)' }}>
              <span>SERVICE: {selected.primary_service ?? '—'}</span>
              <span>{fmtDate(selected.created_at)}</span>
            </div>
            <button
              className="btn btn-primary"
              disabled={busyId !== null}
              onClick={() => void handleInvestigate(selected)}
            >
              <Play size={13} /> {busyId === selected.incident_id ? 'Executing Pipeline…' : 'Launch 3-Agent Investigation'}
            </button>
          </div>
        )}
      </div>
    </div>
  );
}
