import { useEffect, useState } from 'react';
import {
  AlertTriangle,
  ArrowLeft,
  CheckCircle2,
  Cpu,
  Printer,
  ShieldCheck,
  XCircle,
} from 'lucide-react';
import { api } from '../api';
import { Badge, SynthesisBadge, fmtCategory, fmtDate, fmtMoney } from '../components/Badges';
import type { InvestigationDetail } from '../types';

interface InvestigationDetailProps {
  investigationId: string;
  onBack: () => void;
}

function ConfidenceRing({ score, label }: { score: number; label: string }) {
  const r = 42;
  const circ = 2 * Math.PI * r;
  const clamped = Math.max(0, Math.min(1, score));
  const stroke = label === 'HIGH' ? '#10b981' : label === 'MEDIUM' ? '#f59e0b' : '#f43f5e';
  return (
    <div style={{ position: 'relative', width: 108, height: 108, flexShrink: 0 }}>
      <svg width={108} height={108} viewBox="0 0 108 108" style={{ transform: 'rotate(-90deg)' }}>
        <circle cx={54} cy={54} r={r} fill="none" stroke="rgba(148,163,184,0.14)" strokeWidth={7} />
        <circle
          cx={54}
          cy={54}
          r={r}
          fill="none"
          stroke={stroke}
          strokeWidth={7}
          strokeLinecap="round"
          strokeDasharray={circ}
          strokeDashoffset={circ * (1 - clamped)}
          style={{ filter: `drop-shadow(0 0 6px ${stroke})` }}
        />
      </svg>
      <div
        style={{
          position: 'absolute',
          inset: 0,
          display: 'flex',
          flexDirection: 'column',
          alignItems: 'center',
          justifyContent: 'center',
        }}
      >
        <span className="display tabular" style={{ fontSize: 22, fontWeight: 700, color: 'var(--text-bright)' }}>
          {(clamped * 100).toFixed(0)}%
        </span>
        <span className="micro" style={{ color: stroke, fontSize: 9.5 }}>{label}</span>
      </div>
    </div>
  );
}

export function InvestigationDetailPage({ investigationId, onBack }: InvestigationDetailProps) {
  const [detail, setDetail] = useState<InvestigationDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [evidenceTab, setEvidenceTab] = useState<'transactions' | 'logs' | 'docs'>('transactions');

  const [reviewer, setReviewer] = useState('security.lead');
  const [feedback, setFeedback] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);

  const load = async () => {
    setLoading(true);
    setError(null);
    try {
      setDetail(await api.getInvestigation(investigationId));
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load dossier.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void load();
  }, [investigationId]);

  const handleDecision = async (decision: 'approved' | 'rejected') => {
    if (!reviewer.trim()) {
      setError('Reviewer identifier is required.');
      return;
    }
    setSubmitting(true);
    setError(null);
    setNotice(null);
    try {
      await api.submitDecision(investigationId, {
        decision,
        reviewer: reviewer.trim(),
        feedback: feedback.trim(),
      });
      setFeedback('');
      setNotice(`AUDIT RECORDED // ${decision.toUpperCase()}. No automated action executed.`);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to record decision.');
    } finally {
      setSubmitting(false);
    }
  };

  if (loading && !detail) {
    return <div className="panel hud empty-state">DECRYPTING INVESTIGATION DOSSIER…</div>;
  }
  if (error && !detail) {
    return (
      <div className="banner error">
        <AlertTriangle size={15} />
        <span>{error}</span>
      </div>
    );
  }
  if (!detail) return null;

  const { report, steps, approval_history: history } = detail;
  const conf = report.confidence;

  return (
    <div className="stack-md">
      <div className="row-between no-print">
        <button className="btn btn-sm" onClick={onBack}>
          <ArrowLeft size={13} /> Return to Queue
        </button>
        <button className="btn btn-sm" onClick={() => window.print()}>
          <Printer size={13} /> Export / Print Dossier
        </button>
      </div>

      {error && (
        <div className="banner error">
          <AlertTriangle size={15} />
          <span>{error}</span>
        </div>
      )}
      {notice && <div className="banner ok">{notice}</div>}

      {/* Hero Diagnosis Header with Radial Confidence Gauge */}
      <div className="panel hud">
        <div className="row-between" style={{ alignItems: 'center', gap: 20 }}>
          <div style={{ flex: '1 1 420px' }}>
            <div className="row-gap" style={{ marginBottom: 8 }}>
              <span className="mono" style={{ color: 'var(--cyan)', fontWeight: 600 }}>{report.investigation_id}</span>
              {report.incident_id && <span className="badge neutral mono">{report.incident_id}</span>}
              <Badge label={fmtCategory(report.error_category)} variant="critical" />
              <SynthesisBadge mode={report.synthesis_mode} isMock={report.is_mock} />
              <Badge label={report.approval_status} />
            </div>
            <h1 className="page-title" style={{ fontSize: 20, marginBottom: 6 }}>{report.query}</h1>
            <p style={{ margin: 0, color: 'var(--text-secondary)', fontSize: 13 }}>{report.summary}</p>
            <div className="mono" style={{ marginTop: 10, fontSize: 11, color: 'var(--text-muted)' }}>
              LATENCY: {detail.latency_ms.toFixed(2)} ms · PEAK_RSS: {detail.peak_ram_mb ?? '—'} MB
              {report.fallback_reason ? ` · FALLBACK: ${report.fallback_reason}` : ''}
            </div>
          </div>
          <ConfidenceRing score={conf.score} label={conf.label} />
        </div>
      </div>

      {/* Horizontal 3-Agent Sequential Execution Pipeline */}
      <div className="pipeline-flow">
        {steps.map((s) => (
          <div key={s.step_order} className="pipeline-node">
            <div className="row-between" style={{ marginBottom: 4 }}>
              <span className="micro" style={{ color: 'var(--cyan)' }}>
                0{s.step_order} // {s.agent_name}
              </span>
              <span className="mono" style={{ fontSize: 10.5, color: 'var(--text-muted)' }}>
                {s.duration_ms.toFixed(1)} ms
              </span>
            </div>
            <div className="mono" style={{ fontSize: 11, color: 'var(--text-bright)', marginBottom: 6 }}>
              {s.state_transition}
            </div>
            {s.tool_calls.length > 0 ? (
              <div className="stack-sm" style={{ gap: 4 }}>
                {s.tool_calls.map((tc, i) => (
                  <div key={i} className="mono" style={{ fontSize: 10.5, color: 'var(--text-secondary)' }}>
                    ▸ {tc.tool_name}() → <span style={{ color: 'var(--cyan)' }}>{tc.result_count}</span>
                  </div>
                ))}
              </div>
            ) : (
              <div className="mono" style={{ fontSize: 10.5, color: 'var(--text-muted)' }}>
                <Cpu size={10} style={{ verticalAlign: 'middle', marginRight: 4 }} />
                {s.agent_name === 'root_cause_analysis_agent' && report.synthesis_mode === 'ollama_llm'
                  ? `ollama · ${report.model_name ?? 'qwen2.5:3b'}`
                  : s.agent_name === 'root_cause_analysis_agent' && report.synthesis_mode === 'mock_llm'
                    ? 'mock llm synthesis'
                    : 'deterministic synthesis'}
              </div>
            )}
          </div>
        ))}
      </div>

      {/* Main Split Workspace */}
      <div className="grid-report">
        <div className="stack-md">
          {/* Root Cause */}
          <div className="panel hud">
            <div className="panel-head">
              <h3 className="panel-title">Probable Root Cause</h3>
              {report.ungrounded_citations_stripped > 0 && (
                <Badge label={`${report.ungrounded_citations_stripped} ungrounded stripped`} variant="high" />
              )}
            </div>
            <p style={{ margin: '0 0 12px', fontSize: 14, color: 'var(--text-bright)', lineHeight: 1.65 }}>
              {report.probable_root_cause}
            </p>
            {report.alternative_explanations.length > 0 && (
              <div className="sub-box">
                <div className="micro" style={{ marginBottom: 6 }}>Alternative Hypotheses</div>
                <ul style={{ margin: 0, paddingLeft: 18, color: 'var(--text-secondary)', fontSize: 12.5 }}>
                  {report.alternative_explanations.map((alt, i) => (
                    <li key={i} style={{ marginBottom: 3 }}>{alt}</li>
                  ))}
                </ul>
              </div>
            )}
          </div>

          {/* Evidence Matrix */}
          <div className="panel">
            <div className="tabs">
              <button className={`tab-btn ${evidenceTab === 'transactions' ? 'active' : ''}`} onClick={() => setEvidenceTab('transactions')}>
                Transactions ({report.transaction_evidence.length})
              </button>
              <button className={`tab-btn ${evidenceTab === 'logs' ? 'active' : ''}`} onClick={() => setEvidenceTab('logs')}>
                Correlated Logs ({report.application_log_evidence.length})
              </button>
              <button className={`tab-btn ${evidenceTab === 'docs' ? 'active' : ''}`} onClick={() => setEvidenceTab('docs')}>
                Runbook Citations ({report.documentation_references.length})
              </button>
            </div>

            {evidenceTab === 'transactions' && (
              report.transaction_evidence.length === 0 ? (
                <div className="empty-state">NO TRANSACTION EVIDENCE</div>
              ) : (
                <div className="table-wrap">
                  <table className="table">
                    <thead>
                      <tr>
                        <th>TX ID</th>
                        <th>Corp / Entity</th>
                        <th>Amount</th>
                        <th>Status / Code</th>
                        <th>Rule Flags</th>
                      </tr>
                    </thead>
                    <tbody>
                      {report.transaction_evidence.map((tx) => (
                        <tr key={tx.tx_id}>
                          <td className="mono" style={{ color: 'var(--cyan)' }}>{tx.tx_id}</td>
                          <td>
                            <div className="mono">{tx.corporate_id ?? '—'}</div>
                            <div style={{ fontSize: 11, color: 'var(--text-muted)' }}>{tx.legal_entity_code ?? 'null'}</div>
                          </td>
                          <td className="mono tabular">{fmtMoney(tx.amount, tx.currency)}</td>
                          <td>
                            <Badge label={tx.status} />
                            {tx.error_code && <div className="mono" style={{ fontSize: 10.5, marginTop: 3 }}>{tx.error_code}</div>}
                          </td>
                          <td>
                            <div className="row-gap">
                              {tx.finding_codes.map((c) => (
                                <span key={c} className="badge neutral mono" style={{ fontSize: 9.5 }}>{c}</span>
                              ))}
                            </div>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )
            )}

            {evidenceTab === 'logs' && (
              report.application_log_evidence.length === 0 ? (
                <div className="empty-state">NO CORRELATED LOGS</div>
              ) : (
                <div>
                  {report.application_log_evidence.map((l, i) => (
                    <div key={`${l.log_ref_id ?? 'l'}-${i}`} className={`log-row lvl-${l.level.toLowerCase()}`}>
                      <span className="mono" style={{ fontSize: 10.5, color: 'var(--text-muted)' }}>{l.log_ref_id ?? fmtDate(l.log_timestamp)}</span>
                      <Badge label={l.level} />
                      <span className="mono" style={{ fontSize: 11, color: 'var(--cyan)' }}>{l.service ?? '—'}</span>
                      <div>
                        {l.error_code && <span className="badge neutral mono" style={{ marginRight: 6, fontSize: 9.5 }}>{l.error_code}</span>}
                        {l.message}
                      </div>
                    </div>
                  ))}
                </div>
              )
            )}

            {evidenceTab === 'docs' && (
              report.documentation_references.length === 0 ? (
                <div className="empty-state">NO DOCUMENT CITATIONS</div>
              ) : (
                <div className="stack-sm">
                  {report.documentation_references.map((d) => (
                    <div key={d.chunk_id} className="sub-box">
                      <div className="row-between" style={{ marginBottom: 5 }}>
                        <div className="row-gap">
                          <span className="badge info mono">{d.doc_id}</span>
                          <strong style={{ color: 'var(--text-bright)', fontSize: 13 }}>{d.title}</strong>
                        </div>
                        <span className="mono" style={{ fontSize: 11, color: 'var(--cyan)' }}>
                          {d.retrieval_method} · {d.score.toFixed(3)}
                        </span>
                      </div>
                      <div style={{ fontSize: 12.5, color: 'var(--text-secondary)' }}>{d.snippet}</div>
                      <div className="mono" style={{ fontSize: 10.5, color: 'var(--text-muted)', marginTop: 6 }}>
                        chunk={d.chunk_id} · service={d.service ?? 'general'}
                      </div>
                    </div>
                  ))}
                </div>
              )
            )}
          </div>

          {/* Corrective Recommendations */}
          <div className="panel">
            <div className="panel-head">
              <div>
                <h3 className="panel-title">Corrective Recommendations</h3>
                <p className="panel-sub">Advisory only — requires explicit human authorization</p>
              </div>
              <Badge label="MANUAL_APPROVAL_REQUIRED" variant="high" />
            </div>
            <div className="stack-sm">
              {report.recommended_corrective_actions.map((act) => (
                <div key={act.action_id} className="sub-box" style={{ borderLeft: '2px solid var(--amber)' }}>
                  <div className="row-between" style={{ marginBottom: 4 }}>
                    <div className="row-gap">
                      <span className="mono" style={{ color: 'var(--cyan)', fontWeight: 600 }}>{act.action_id}</span>
                      <strong style={{ color: 'var(--text-bright)' }}>{act.title}</strong>
                    </div>
                    <Badge label={act.priority} />
                  </div>
                  <p style={{ margin: '4px 0 6px', fontSize: 12.5, color: 'var(--text-secondary)' }}>{act.description}</p>
                  {act.supporting_doc_ids.length > 0 && (
                    <div className="row-gap">
                      <span className="micro">REF:</span>
                      {act.supporting_doc_ids.map((id) => <span key={id} className="badge info mono">{id}</span>)}
                    </div>
                  )}
                </div>
              ))}
            </div>
          </div>
        </div>

        {/* Right Column: Confidence Breakdown + Human Authorization Gate */}
        <div className="stack-md">
          <div className="panel">
            <div className="panel-head">
              <h3 className="panel-title">Heuristic Confidence Basis</h3>
            </div>
            <div className="bar-list" style={{ marginBottom: 10 }}>
              <div className="bar-row" style={{ gridTemplateColumns: '132px minmax(0,1fr) 38px' }}>
                <span className="micro" style={{ fontSize: 9.5 }}>Rule strength 40%</span>
                <div className="bar-track"><div className="bar-fill ok" style={{ width: `${conf.deterministic_rule_strength * 100}%` }} /></div>
                <span className="bar-val">{(conf.deterministic_rule_strength * 100).toFixed(0)}%</span>
              </div>
              <div className="bar-row" style={{ gridTemplateColumns: '132px minmax(0,1fr) 38px' }}>
                <span className="micro" style={{ fontSize: 9.5 }}>Log coverage 35%</span>
                <div className="bar-track"><div className="bar-fill low" style={{ width: `${conf.log_correlation_coverage * 100}%` }} /></div>
                <span className="bar-val">{(conf.log_correlation_coverage * 100).toFixed(0)}%</span>
              </div>
              <div className="bar-row" style={{ gridTemplateColumns: '132px minmax(0,1fr) 38px' }}>
                <span className="micro" style={{ fontSize: 9.5 }}>Doc support 25%</span>
                <div className="bar-track"><div className="bar-fill medium" style={{ width: `${conf.doc_support_score * 100}%` }} /></div>
                <span className="bar-val">{(conf.doc_support_score * 100).toFixed(0)}%</span>
              </div>
            </div>
            <div style={{ fontSize: 11.5, color: 'var(--text-muted)' }}>{conf.interpretation}</div>
          </div>

          <div className="panel hud no-print">
            <div className="panel-head">
              <div className="row-gap">
                <ShieldCheck size={15} color="var(--cyan)" />
                <h3 className="panel-title">Authorization Gate</h3>
              </div>
              <Badge label={report.approval_status} />
            </div>
            <div className="stack-sm">
              <label>
                <span className="micro" style={{ display: 'block', marginBottom: 4 }}>Reviewer ID</span>
                <input className="input" style={{ width: '100%' }} value={reviewer} onChange={(e) => setReviewer(e.target.value)} />
              </label>
              <label>
                <span className="micro" style={{ display: 'block', marginBottom: 4 }}>Verification Notes</span>
                <textarea className="textarea" placeholder="Record approval conditions or rejection rationale…" value={feedback} onChange={(e) => setFeedback(e.target.value)} />
              </label>
              <div className="row-gap">
                <button className="btn btn-approve" style={{ flex: 1 }} disabled={submitting} onClick={() => void handleDecision('approved')}>
                  <CheckCircle2 size={13} /> Approve
                </button>
                <button className="btn btn-reject" style={{ flex: 1 }} disabled={submitting} onClick={() => void handleDecision('rejected')}>
                  <XCircle size={13} /> Reject
                </button>
              </div>
            </div>

            <div style={{ borderTop: '1px solid var(--line-subtle)', marginTop: 14, paddingTop: 12 }}>
              <div className="micro" style={{ marginBottom: 8 }}>Audit Trail ({history.length})</div>
              {history.length === 0 ? (
                <div className="mono" style={{ fontSize: 11.5, color: 'var(--text-muted)' }}>AWAITING FIRST REVIEW</div>
              ) : (
                <div className="stack-sm">
                  {history.map((rec) => (
                    <div key={rec.id} className="sub-box" style={{ padding: '8px 10px' }}>
                      <div className="row-between">
                        <Badge label={rec.decision} />
                        <span className="mono" style={{ fontSize: 10, color: 'var(--text-muted)' }}>{fmtDate(rec.created_at)}</span>
                      </div>
                      <div style={{ fontSize: 12.5, fontWeight: 500, marginTop: 4 }}>{rec.reviewer}</div>
                      {rec.feedback && <div style={{ fontSize: 12, color: 'var(--text-secondary)', marginTop: 2 }}>{rec.feedback}</div>}
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
