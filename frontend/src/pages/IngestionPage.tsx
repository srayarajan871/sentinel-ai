import { useEffect, useRef, useState } from 'react';
import { AlertTriangle, CheckCircle2, FileCode2, FileText, TableProperties, UploadCloud } from 'lucide-react';
import { api } from '../api';
import { Badge, fmtDate } from '../components/Badges';
import type { GenericIngestionResponse, IngestionRunRead } from '../types';

interface DropBayProps {
  title: string;
  subtitle: string;
  accept: string;
  endpoint: string;
  extraQuery?: Record<string, string>;
  tag: string;
  icon: typeof UploadCloud;
  onUploaded: (res: GenericIngestionResponse) => void;
  onError: (msg: string) => void;
}

function DropBay({ title, subtitle, accept, endpoint, extraQuery, tag, icon: Icon, onUploaded, onError }: DropBayProps) {
  const inputRef = useRef<HTMLInputElement | null>(null);
  const [dragging, setDragging] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [pickedName, setPickedName] = useState<string | null>(null);

  const sendFile = async (file: File) => {
    setPickedName(file.name);
    setUploading(true);
    try {
      const res = await api.uploadFile(endpoint, file, extraQuery);
      if (endpoint === '/ingest/transactions') {
        await api.detectIncidents();
      }
      onUploaded(res);
    } catch (err) {
      onError(err instanceof Error ? err.message : 'Upload failed.');
    } finally {
      setUploading(false);
    }
  };

  return (
    <div
      className={`dropzone ${dragging ? 'drag-active' : ''}`}
      onDragOver={(e) => {
        e.preventDefault();
        setDragging(true);
      }}
      onDragLeave={() => setDragging(false)}
      onDrop={(e) => {
        e.preventDefault();
        setDragging(false);
        const f = e.dataTransfer.files?.[0];
        if (f) void sendFile(f);
      }}
      onClick={() => inputRef.current?.click()}
      role="button"
      tabIndex={0}
      onKeyDown={(e) => {
        if (e.key === 'Enter' || e.key === ' ') inputRef.current?.click();
      }}
    >
      <input
        ref={inputRef}
        type="file"
        accept={accept}
        style={{ display: 'none' }}
        onChange={(e) => {
          const f = e.target.files?.[0];
          if (f) void sendFile(f);
          e.target.value = '';
        }}
      />
      <div className="hex-emblem" style={{ margin: '0 auto 10px' }}>
        <Icon size={16} />
      </div>
      <div className="micro" style={{ color: 'var(--cyan)', marginBottom: 4 }}>{tag}</div>
      <div style={{ fontFamily: 'var(--display)', fontWeight: 600, fontSize: 14, color: 'var(--text-bright)' }}>
        {title}
      </div>
      <div style={{ fontSize: 12, color: 'var(--text-muted)', marginTop: 3 }}>{subtitle}</div>
      <div className="mono" style={{ fontSize: 10.5, color: 'var(--text-secondary)', marginTop: 10 }}>
        {uploading
          ? `UPLOADING ${pickedName}…`
          : dragging
            ? 'RELEASE TO INGEST'
            : `DROP FILE OR CLICK (${accept})`}
      </div>
    </div>
  );
}

export function IngestionPage() {
  const [runs, setRuns] = useState<IngestionRunRead[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [lastResult, setLastResult] = useState<GenericIngestionResponse | null>(null);

  const loadRuns = async () => {
    setLoading(true);
    try {
      const resp = await api.listIngestionRuns(25);
      setRuns(resp.items);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load ingestion runs.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void loadRuns();
  }, []);

  const handleUploaded = (res: GenericIngestionResponse) => {
    setError(null);
    setLastResult(res);
    void loadRuns();
  };

  return (
    <div className="stack-md">
      <div className="page-header">
        <div>
          <span className="micro">DATA INGESTION // STREAMING PIPELINE</span>
          <h1 className="page-title">Upload & Indexing Bays</h1>
          <p className="page-desc">Drag and drop CSV ledgers, JSONL/text logs, or TXT/PDF technical runbooks directly into SQLite + FTS5.</p>
        </div>
      </div>

      {error && (
        <div className="banner error">
          <AlertTriangle size={15} />
          <span>{error}</span>
        </div>
      )}
      {lastResult && (
        <div className="banner ok">
          <CheckCircle2 size={15} />
          <span>
            INGESTED <strong>{lastResult.ingestion_run.filename}</strong> ({lastResult.ingestion_run.source_type}) —{' '}
            {lastResult.ingestion_run.records_inserted} inserted · {lastResult.ingestion_run.duplicates_skipped} duplicates ·{' '}
            {lastResult.ingestion_run.malformed_count} malformed
          </span>
        </div>
      )}

      <div className="grid-3">
        <DropBay
          tag="LEDGER // CSV"
          title="Transactions Batch"
          subtitle="Validates schema, auto-runs rules & updates incidents"
          accept=".csv"
          endpoint="/ingest/transactions"
          extraQuery={{ auto_analyze: 'true' }}
          icon={TableProperties}
          onUploaded={handleUploaded}
          onError={setError}
        />
        <DropBay
          tag="TELEMETRY // JSONL + TEXT"
          title="Application Logs"
          subtitle="Parses levels, timestamps, CORR/TX IDs & SHA-256 dedup"
          accept=".jsonl,.json,.log,.txt"
          endpoint="/ingest/logs"
          icon={FileCode2}
          onUploaded={handleUploaded}
          onError={setError}
        />
        <DropBay
          tag="KNOWLEDGE // TXT + PDF"
          title="Technical Runbooks"
          subtitle="Extracts, chunks & synchronizes directly to FTS5 index"
          accept=".txt,.md,.pdf"
          endpoint="/ingest/documents"
          icon={FileText}
          onUploaded={handleUploaded}
          onError={setError}
        />
      </div>

      <div className="grid-2">
        <DropBay
          tag="MASTER // ENTITIES"
          title="Corporate Entities CSV"
          subtitle="Authoritative legal entity mapping for deterministic rules"
          accept=".csv"
          endpoint="/ingest/reference/entities"
          icon={UploadCloud}
          onUploaded={handleUploaded}
          onError={setError}
        />
        <DropBay
          tag="MASTER // ACCOUNTS"
          title="Accounts Registry CSV"
          subtitle="Account ownership & currency master data"
          accept=".csv"
          endpoint="/ingest/reference/accounts"
          icon={UploadCloud}
          onUploaded={handleUploaded}
          onError={setError}
        />
      </div>

      <div className="panel hud">
        <div className="panel-head">
          <h3 className="panel-title">Ingestion Audit Ledger</h3>
          <span className="micro">{runs.length} RECENT RUNS</span>
        </div>
        {loading ? (
          <div className="empty-state">LOADING AUDIT LEDGER…</div>
        ) : runs.length === 0 ? (
          <div className="empty-state">NO INGESTION RUNS RECORDED</div>
        ) : (
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr>
                  <th>Run</th>
                  <th>Source</th>
                  <th>Filename</th>
                  <th>Recv</th>
                  <th>Ins</th>
                  <th>Dup</th>
                  <th>Bad</th>
                  <th>Timestamp</th>
                </tr>
              </thead>
              <tbody>
                {runs.map((r) => (
                  <tr key={r.id}>
                    <td className="mono" style={{ color: 'var(--cyan)' }}>#{r.id}</td>
                    <td><Badge label={r.source_type} variant="neutral" /></td>
                    <td className="mono" style={{ fontSize: 11.5 }}>{r.filename}</td>
                    <td className="mono tabular">{r.records_received}</td>
                    <td className="mono tabular" style={{ color: 'var(--emerald)' }}>{r.records_inserted}</td>
                    <td className="mono tabular">{r.duplicates_skipped}</td>
                    <td className="mono tabular" style={{ color: r.malformed_count > 0 ? 'var(--rose)' : undefined }}>{r.malformed_count}</td>
                    <td style={{ color: 'var(--text-muted)', fontSize: 11.5 }}>{fmtDate(r.created_at)}</td>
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
