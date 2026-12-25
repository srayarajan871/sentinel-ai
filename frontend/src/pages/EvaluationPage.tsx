import { useEffect, useState } from 'react';
import { AlertTriangle, BarChart3, CheckCircle2, Clock } from 'lucide-react';
import { api } from '../api';
import { Badge, fmtCategory } from '../components/Badges';
import type { BenchmarksResponse } from '../types';

export function EvaluationPage() {
  const [data, setData] = useState<BenchmarksResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    void (async () => {
      try {
        setData(await api.benchmarks());
      } catch (err) {
        setError(err instanceof Error ? err.message : 'Failed to load benchmark artifacts.');
      } finally {
        setLoading(false);
      }
    })();
  }, []);

  if (loading) {
    return <div className="panel hud empty-state">LOADING BENCHMARK ARTIFACTS…</div>;
  }
  if (error) {
    return (
      <div className="banner error">
        <AlertTriangle size={15} />
        <span>{error}</span>
      </div>
    );
  }
  if (!data) return null;

  const p1 = data.phase1_profile;
  const p2 = data.phase2_profile;
  const p3 = data.phase3_retrieval;
  const p4 = data.phase4_investigation;
  const p5 = data.phase5_ollama;
  const fts = p3?.retrieval_evaluation.modes.fts;

  const ramStages = [
    { label: 'Phase 1 · CSV + Rules', mb: p1?.memory_mb.peak_observed_rss_mb ?? 0 },
    { label: 'Phase 2 · + 1,000 Logs', mb: p2?.memory_mb.peak_observed_rss_mb ?? 0 },
    { label: 'Phase 3 · FTS5 Retrieval', mb: p3?.memory_mb.peak_observed_rss_mb ?? 0 },
    { label: 'Phase 4 · 30-Scn Agents', mb: p4?.performance.peak_rss_mb ?? 0 },
  ];
  const maxRam = Math.max(100, ...ramStages.map((s) => s.mb));

  return (
    <div className="stack-md">
      <div className="page-header">
        <div>
          <span className="micro">EVALUATION HARNESS // VERIFIED BENCHMARKS</span>
          <h1 className="page-title">Model, Retrieval & Memory Telemetry</h1>
          <p className="page-desc">Actual measurements loaded directly from <code>benchmarks/*.json</code> — zero fabricated metrics.</p>
        </div>
      </div>

      <div className="banner info">
        <BarChart3 size={15} />
        <span>{data.methodology_note}</span>
      </div>

      {/* Top KPI Row */}
      <div className="grid-4">
        <div className="metric-block edge-cyan">
          <div className="metric-k">FTS5 Retrieval MRR</div>
          <div className="metric-v">{fts ? fts.mrr.toFixed(2) : '—'}</div>
          <div className="metric-meta">
            {fts ? `Recall@3: ${(fts.metrics_by_k['@3'].recall * 100).toFixed(0)}% · ${fts.avg_latency_ms} ms` : 'Pending'}
          </div>
        </div>
        <div className="metric-block edge-emerald">
          <div className="metric-k">30-Scn Completion</div>
          <div className="metric-v">{p4 ? `${(p4.completion_rate * 100).toFixed(0)}%` : '—'}</div>
          <div className="metric-meta">
            {p4 ? `${p4.scenario_count} scenarios · Macro F1 ${p4.classification.macro_f1.toFixed(2)}` : 'Pending'}
          </div>
        </div>
        <div className="metric-block edge-blue">
          <div className="metric-k">Avg Investigation</div>
          <div className="metric-v">{p4 ? `${p4.performance.avg_investigation_latency_ms}ms` : '—'}</div>
          <div className="metric-meta">deterministic_fallback mode</div>
        </div>
        <div className="metric-block edge-violet">
          <div className="metric-k">Peak RSS (8 GB Budget)</div>
          <div className="metric-v">{p4 ? `${p4.performance.peak_rss_mb}M` : '—'}</div>
          <div className="metric-meta">~1% of 8,192 MB system target</div>
        </div>
      </div>

      {/* Memory + Retrieval */}
      <div className="grid-2">
        <div className="panel hud">
          <div className="panel-head">
            <div>
              <h3 className="panel-title">Peak Process RAM Progression</h3>
              <p className="panel-sub">Measured via psutil RSS snapshots per phase (MB)</p>
            </div>
            <span className="micro">BUDGET: 8,192 MB</span>
          </div>
          <div className="bar-list">
            {ramStages.map((s) => (
              <div className="bar-row" key={s.label} style={{ gridTemplateColumns: '185px minmax(0,1fr) 64px' }}>
                <span className="bar-label">{s.label}</span>
                <div className="bar-track">
                  <div className="bar-fill" style={{ width: `${(s.mb / maxRam) * 100}%` }} />
                </div>
                <span className="bar-val">{s.mb.toFixed(1)} MB</span>
              </div>
            ))}
          </div>
        </div>

        <div className="panel hud">
          <div className="panel-head">
            <div>
              <h3 className="panel-title">SQLite FTS5 Retrieval Metrics</h3>
              <p className="panel-sub">30 scenario queries across 20 runbooks (16 TXT + 4 PDF)</p>
            </div>
            <Badge label="VERIFIED BASELINE" variant="ok" />
          </div>
          {!fts ? (
            <div className="empty-state">NO RETRIEVAL ARTIFACT FOUND</div>
          ) : (
            <div className="bar-list">
              {Object.entries(fts.metrics_by_k).map(([k, vals]) => (
                <div key={k} className="stack-sm" style={{ gap: 5 }}>
                  <div className="bar-row" style={{ gridTemplateColumns: '130px minmax(0,1fr) 48px' }}>
                    <span className="mono" style={{ fontSize: 11 }}>Precision{k}</span>
                    <div className="bar-track"><div className="bar-fill low" style={{ width: `${vals.precision * 100}%` }} /></div>
                    <span className="bar-val">{(vals.precision * 100).toFixed(1)}%</span>
                  </div>
                  <div className="bar-row" style={{ gridTemplateColumns: '130px minmax(0,1fr) 48px' }}>
                    <span className="mono" style={{ fontSize: 11 }}>Recall{k}</span>
                    <div className="bar-track"><div className="bar-fill ok" style={{ width: `${vals.recall * 100}%` }} /></div>
                    <span className="bar-val">{(vals.recall * 100).toFixed(1)}%</span>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>

      {/* Live Ollama Qwen 2.5 3B vs Deterministic Blind Benchmark */}
      {p5 && (
        <div className="panel hud">
          <div className="panel-head">
            <div>
              <h3 className="panel-title">Live Ollama {p5.model_name} vs. Deterministic Fallback</h3>
              <p className="panel-sub">
                Real local CPU inference across {p5.blind_scenarios_tested} blind outages (num_ctx={p5.num_ctx}, keep_alive=0, zero mocks)
              </p>
            </div>
            <Badge
              label={`${p5.ollama_llm_succeeded}/${p5.blind_scenarios_tested} VERIFIED`}
              variant="ok"
            />
          </div>

          <div className="grid-4" style={{ marginBottom: 14 }}>
            <div className="metric-block edge-emerald">
              <div className="metric-k">LLM Synthesis Accuracy</div>
              <div className="metric-v">{(p5.llm_pipeline_accuracy * 100).toFixed(0)}%</div>
              <div className="metric-meta">vs {(p5.deterministic_accuracy * 100).toFixed(0)}% deterministic</div>
            </div>
            <div className="metric-block edge-cyan">
              <div className="metric-k">Ollama Throughput</div>
              <div className="metric-v">{p5.approx_tokens_per_sec.toFixed(1)} tok/s</div>
              <div className="metric-meta">avg {p5.avg_tokens_generated.toFixed(0)} tokens / report</div>
            </div>
            <div className="metric-block edge-blue">
              <div className="metric-k">Avg LLM Latency</div>
              <div className="metric-v">{(p5.avg_ollama_latency_ms / 1000).toFixed(1)}s</div>
              <div className="metric-meta">vs {p5.avg_deterministic_latency_ms} ms deterministic</div>
            </div>
            <div className="metric-block edge-violet">
              <div className="metric-k">Ungrounded Citations</div>
              <div className="metric-v">{p5.ungrounded_citations_stripped}</div>
              <div className="metric-meta">Python RSS {p5.python_peak_rss_mb} MB</div>
            </div>
          </div>

          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr>
                  <th>Blind Fault</th>
                  <th>Incident</th>
                  <th>Mode</th>
                  <th>Tokens</th>
                  <th>Det / LLM Time</th>
                  <th>LLM Summary Excerpt</th>
                </tr>
              </thead>
              <tbody>
                {p5.results.map((r) => (
                  <tr key={r.incident_id}>
                    <td style={{ fontWeight: 500, color: 'var(--text-bright)' }}>{fmtCategory(r.fault_key)}</td>
                    <td className="mono" style={{ color: 'var(--cyan)' }}>{r.incident_id}</td>
                    <td><Badge label={r.llm_synthesis_mode === 'ollama_llm' ? 'OLLAMA LLM' : 'FALLBACK'} variant={r.llm_synthesis_mode === 'ollama_llm' ? 'ok' : 'medium'} /></td>
                    <td className="mono tabular">{r.llm_tokens_generated}</td>
                    <td className="mono tabular">{r.det_latency_ms.toFixed(1)} ms / {(r.llm_latency_ms / 1000).toFixed(1)}s</td>
                    <td style={{ fontSize: 12, color: 'var(--text-secondary)', maxWidth: 380 }}>{r.llm_summary_excerpt}…</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="panel-sub" style={{ marginTop: 10 }}>{p5.note}</p>
        </div>
      )}

      {/* Mock vs Real Verification Matrix */}
      <div className="panel hud">
        <div className="panel-head">
          <div>
            <h3 className="panel-title">Mock vs. Real Inference Verification Matrix</h3>
            <p className="panel-sub">Explicit separation of automated mock tests, deterministic baselines, and pending runtimes</p>
          </div>
        </div>
        <div className="table-wrap">
          <table className="table">
            <thead>
              <tr>
                <th>Suite</th>
                <th>Engine</th>
                <th>Status</th>
                <th>Measured Detail</th>
              </tr>
            </thead>
            <tbody>
              {data.verification_matrix.map((row) => (
                <tr key={row.suite}>
                  <td style={{ fontWeight: 500, color: 'var(--text-bright)' }}>{row.suite}</td>
                  <td style={{ color: 'var(--text-secondary)' }}>{row.engine}</td>
                  <td>
                    <span className={`badge ${row.status === 'VERIFIED' ? 'ok' : 'medium'}`}>
                      {row.status === 'VERIFIED' ? <CheckCircle2 size={11} /> : <Clock size={11} />}
                      {row.status.replace('_', ' ')}
                    </span>
                  </td>
                  <td className="mono" style={{ fontSize: 11.5 }}>{row.detail}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {/* Per-Scenario Investigation Table */}
      {p4 && (
        <div className="panel">
          <div className="panel-head">
            <h3 className="panel-title">30-Scenario Evaluation Breakdown</h3>
            <span className="micro">ISOLATED GROUND TRUTH</span>
          </div>
          <div className="table-wrap" style={{ maxHeight: 420, overflowY: 'auto' }}>
            <table className="table">
              <thead>
                <tr>
                  <th>Scenario</th>
                  <th>Expected</th>
                  <th>Predicted</th>
                  <th>Result</th>
                  <th>Conf</th>
                  <th>TX / Log / Doc Recall</th>
                  <th>Latency</th>
                </tr>
              </thead>
              <tbody>
                {p4.per_scenario.map((s) => (
                  <tr key={s.scenario_id}>
                    <td className="mono" style={{ color: 'var(--cyan)' }}>{s.scenario_id}</td>
                    <td>{fmtCategory(s.expected_category)}</td>
                    <td>{fmtCategory(s.predicted_category)}</td>
                    <td><Badge label={s.correct ? 'MATCH' : 'MISS'} variant={s.correct ? 'ok' : 'critical'} /></td>
                    <td className="mono tabular">{(s.confidence_score * 100).toFixed(0)}%</td>
                    <td className="mono tabular">
                      {(s.tx_recall * 100).toFixed(0)}% / {(s.log_recall * 100).toFixed(0)}% / {(s.doc_recall * 100).toFixed(0)}%
                    </td>
                    <td className="mono tabular">{s.latency_ms.toFixed(1)} ms</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
}
