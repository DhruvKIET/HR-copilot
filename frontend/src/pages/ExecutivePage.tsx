import { useEffect, useState } from "react";
import { api, formatDate, pct, type ExecutiveSummary } from "../api";
import { ShieldIcon } from "../components/Icons";
import { EmptyState, Skeleton } from "../components/ui";
import { useAuth, useToast } from "../state";

function Metric({ label, value, hint }: { label: string; value: string; hint?: string }) {
  return (
    <div className="metric-card">
      <span className="metric-label">{label}</span>
      <strong className="metric-value">{value}</strong>
      {hint && <span className="metric-hint">{hint}</span>}
    </div>
  );
}

function Distribution({ title, data }: { title: string; data: Record<string, number> }) {
  const entries = Object.entries(data).sort((a, b) => b[1] - a[1]);
  const max = Math.max(1, ...entries.map(([, value]) => value));
  return (
    <div className="panel distribution">
      <div className="panel-head">
        <h3>{title}</h3>
      </div>
      {entries.length === 0 ? (
        <p className="muted small">No data yet.</p>
      ) : (
        <ul className="distribution-list">
          {entries.map(([key, value]) => (
            <li key={key}>
              <span className="distribution-label">{key.replaceAll("_", " ")}</span>
              <span className="distribution-bar">
                <span style={{ width: `${Math.round((value / max) * 100)}%` }} />
              </span>
              <span className="distribution-value">{value}</span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

export function ExecutivePage() {
  const { user } = useAuth();
  const { notify } = useToast();
  const [summary, setSummary] = useState<ExecutiveSummary | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    if (!user) return;
    let cancelled = false;
    setLoading(true);
    api
      .executiveSummary()
      .then((data) => {
        if (!cancelled) setSummary(data);
      })
      .catch((error) => {
        if (!cancelled) notify(error instanceof Error ? error.message : "Could not load the summary.", "error");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [user?.id, notify]);

  if (loading) {
    return (
      <div className="page">
        <div className="panel">
          <Skeleton lines={6} />
        </div>
      </div>
    );
  }

  if (!summary) {
    return (
      <div className="page">
        <EmptyState icon={<ShieldIcon size={26} />} title="Summary unavailable">
          The aggregate summary could not be loaded. Individual conversations, cases and documents are not
          available to this role.
        </EmptyState>
      </div>
    );
  }

  return (
    <div className="page">
      <div className="page-head">
        <div>
          <span className="eyebrow">
            <ShieldIcon size={14} /> Read-only aggregate
          </span>
          <h2>Executive overview</h2>
          <p>
            Counts and averages only. Questions, conversations, cases, employee identifiers and document
            contents are never exposed on this view.
          </p>
        </div>
        <span className="muted small">Generated {formatDate(summary.generated_at)}</span>
      </div>

      <div className="metric-grid">
        <Metric label="Questions" value={String(summary.total_questions)} hint="All tracked requests" />
        <Metric label="Answered" value={String(summary.answered)} hint={`${pct(summary.answered_rate)} answer rate`} />
        <Metric label="Escalated" value={String(summary.escalated)} hint="Routed to HR review" />
        <Metric label="Blocked" value={String(summary.refused)} hint="Security or off-topic refusals" />
        <Metric label="Avg sufficiency" value={summary.avg_sufficiency.toFixed(2)} hint="Evidence score" />
        <Metric label="Avg latency" value={`${Math.round(summary.avg_latency_ms)} ms`} hint="End-to-end" />
        <Metric label="Active documents" value={String(summary.active_documents)} />
        <Metric label="Active users" value={String(summary.active_users)} />
      </div>

      <div className="panel-grid">
        <Distribution title="Outcomes" data={summary.by_status} />
        <Distribution title="Topics" data={summary.by_topic} />
        <Distribution title="Escalations by category" data={summary.escalations_by_category} />
        <Distribution title="Escalations by status" data={summary.escalations_by_status} />
      </div>
    </div>
  );
}
