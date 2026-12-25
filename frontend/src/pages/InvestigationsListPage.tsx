import { useEffect, useState } from 'react';
import { AlertTriangle, Play, Terminal } from 'lucide-react';
import { api } from '../api';
import { Badge, SynthesisBadge, fmtCategory, fmtDate } from '../components/Badges';
import type { InvestigationRead } from '../types';

interface InvestigationsListProps {
  ollamaModel?: string | null;
  onSelectInvestigation: (id: string) => void;
}

export function InvestigationsListPage({ ollamaModel = null, onSelectInvestigation }: InvestigationsListProps) {
  const [items, setItems] = useState<InvestigationRead[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [statusFilter, setStatusFilter] = useState('');

  const [query, setQuery] = useState(
    'Why are transactions associated with corporate ID CORP102 failing, and what is the probable root cause?'
  );
  const [useLlm, setUseLlm] = useState(true);
  const [running, setRunning] = useState(false);

  const load = async () => {
    setLoading(true);
    setError(null);
    try {
      const resp = await api.listInvestigations({
        approval_status: statusFilter || undefined,
        limit: 50,
      });
      setItems(resp.items);
      setTotal(resp.total);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load investigations.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void load();
  }, [statusFilter]);

  const handleRun = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!query.trim()) return;
    setRunning(true);
    setError(null);
    try {
      const report = await api.runInvestigation({
        query: query.trim(),
        use_llm: useLlm,
        top_k_docs: 3,
      });
      onSelectInvestigation(report.investigation_id);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Investigation execution failed.');
      setRunning(false);
    }
  };

  return (
    <div className="stack-md">
      <div className="page-header">
        <div>
          <span className="micro">INVESTIGATION WORKSPACE // SEQUENTIAL 3-AGENT PIPELINE</span>
          <h1 className="page-title">Command Terminal & Dossiers</h1>
          <p className="page-desc">Dispatch Triage → Evidence (SQL + Logs + FTS5) → Root-Cause Synthesis sequentially.</p>
        </div>
      </div>

      {error && (
        <div className="banner error">
          <AlertTriangle size={15} />
          <span>{error}</span>
        </div>
      )}

      {/* Command Terminal Launcher */}
      <form onSubmit={(e) => void handleRun(e)} className="prompt-shell">
        <div className="row-between">
          <div className="row-gap">
            <Terminal size={14} color="var(--cyan)" />
            <span className="micro" style={{ color: 'var(--cyan)' }}>SENTINEL://INVESTIGATE/PROMPT</span>
          </div>
          <label className="row-gap" style={{ fontSize: 11.5, color: 'var(--text-secondary)', cursor: 'pointer' }}>
            <input type="checkbox" checked={useLlm} onChange={(e) => setUseLlm(e.target.checked)} />
            <span>Prefer Ollama Qwen 2.5 3B (fallback to deterministic)</span>
          </label>
        </div>
        <textarea
          className="textarea mono"
          style={{
            background: 'transparent',
            border: '1px solid var(--line-subtle)',
            color: 'var(--text-bright)',
            fontSize: 13,
          }}
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          required
          minLength={5}
        />
        <div className="row-between">
          <span className="micro">
            {running
              ? `EXECUTING: 01 TRIAGE → 02 EVIDENCE (SQL/LOGS/FTS5) → 03 SYNTHESIS (${useLlm && ollamaModel ? ollamaModel : 'DETERMINISTIC'})`
              : 'STATE MACHINE: RECEIVED → TRIAGED → EVIDENCE → AWAITING_APPROVAL'}
          </span>
          <button className="btn btn-primary" type="submit" disabled={running}>
            <Play size={13} /> {running ? 'Executing…' : 'Execute Investigation'}
          </button>
        </div>
      </form>

      {/* Dossier Queue */}
      <div className="panel hud">
        <div className="panel-head">
          <div>
            <h3 className="panel-title">Investigation Dossiers ({total})</h3>
            <p className="panel-sub">Select any row to open full evidence matrix and approval console</p>
          </div>
          <div className="chip-row">
            {[
              { v: '', label: 'ALL' },
              { v: 'pending_approval', label: 'PENDING' },
              { v: 'approved', label: 'APPROVED' },
              { v: 'rejected', label: 'REJECTED' },
            ].map((chip) => (
              <button
                key={chip.label}
                className={`chip ${statusFilter === chip.v ? 'active' : ''}`}
                onClick={() => setStatusFilter(chip.v)}
              >
                {chip.label}
              </button>
            ))}
          </div>
        </div>

        {loading ? (
          <div className="empty-state">LOADING DOSSIERS…</div>
        ) : items.length === 0 ? (
          <div className="empty-state">NO DOSSIERS FOUND</div>
        ) : (
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr>
                  <th>Dossier ID</th>
                  <th>Incident</th>
                  <th>Category</th>
                  <th>Synthesis</th>
                  <th>Confidence</th>
                  <th>Gate</th>
                  <th>Latency</th>
                  <th>Timestamp</th>
                </tr>
              </thead>
              <tbody>
                {items.map((inv) => (
                  <tr
                    key={inv.investigation_id}
                    className="clickable"
                    onClick={() => onSelectInvestigation(inv.investigation_id)}
                  >
                    <td className="mono" style={{ color: 'var(--cyan)' }}>{inv.investigation_id}</td>
                    <td className="mono">{inv.incident_id ?? 'AD-HOC'}</td>
                    <td>{fmtCategory(inv.error_category)}</td>
                    <td><SynthesisBadge mode={inv.synthesis_mode} isMock={inv.is_mock} /></td>
                    <td className="mono tabular">
                      {(inv.confidence_score * 100).toFixed(0)}% · {inv.confidence_label}
                    </td>
                    <td><Badge label={inv.approval_status} /></td>
                    <td className="mono tabular">{inv.latency_ms.toFixed(1)} ms</td>
                    <td style={{ color: 'var(--text-muted)', fontSize: 11.5 }}>{fmtDate(inv.created_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}
