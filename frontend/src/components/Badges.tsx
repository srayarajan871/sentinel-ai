export function severityClass(value: string): string {
  const v = value.toUpperCase();
  if (v === 'CRITICAL' || v === 'ERROR' || v === 'REJECTED' || v === 'FAILED' || v === 'TIMEOUT') return 'critical';
  if (v === 'HIGH' || v === 'WARNING' || v === 'WARN') return 'high';
  if (v === 'MEDIUM' || v === 'PENDING_APPROVAL' || v === 'AWAITING_APPROVAL') return 'medium';
  if (v === 'LOW' || v === 'INFO' || v === 'OPEN') return 'low';
  if (v === 'APPROVED' || v === 'COMPLETED' || v === 'CLOSED' || v === 'OK' || v === 'ACTIVE') return 'ok';
  return 'neutral';
}

export function Badge({ label, variant }: { label: string; variant?: string }) {
  const cls = variant ?? severityClass(label);
  return <span className={`badge ${cls}`}>{label.replace(/_/g, ' ')}</span>;
}

export function SynthesisBadge({ mode, isMock }: { mode: string; isMock?: boolean }) {
  if (mode === 'ollama_llm') return <Badge label="OLLAMA · QWEN 3B" variant="ok" />;
  if (mode === 'mock_llm' || isMock) return <Badge label="MOCK LLM" variant="medium" />;
  return <Badge label="DETERMINISTIC" variant="info" />;
}

export function fmtDate(iso: string | null | undefined): string {
  if (!iso) return '—';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString(undefined, {
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  });
}

export function fmtCategory(cat: string | null | undefined): string {
  if (!cat) return 'Uncategorized';
  return cat.replace(/_/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase());
}

export function fmtMoney(amount: number | null, currency: string | null): string {
  if (amount === null || amount === undefined) return '—';
  return `${currency ?? ''} ${amount.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`.trim();
}
