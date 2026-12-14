import { useEffect, useState } from "react";
import {
  api,
  formatDate,
  pct,
  statusLabel,
  type AuditSummary,
  type TraceListItem,
} from "../api";
import { TraceIcon } from "../components/Icons";
import { TraceDrawer } from "../components/TraceDrawer";
import { EmptyState, Skeleton, StatusBadge } from "../components/ui";
import { useAuth, useToast } from "../state";

const PAGE_SIZE = 20;

export function TracesPage() {
  const { user } = useAuth();
  const { notify } = useToast();
  const [summary, setSummary] = useState<AuditSummary | null>(null);
  const [traces, setTraces] = useState<TraceListItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [status, setStatus] = useState("");
  const [role, setRole] = useState("");
  const [region, setRegion] = useState("");
  const [page, setPage] = useState(0);
  const [traceId, setTraceId] = useState<string | null>(null);

  useEffect(() => {
    if (!user) return;
    let cancelled = false;
    setLoading(true);
    const params: Record<string, string> = {
      limit: String(PAGE_SIZE),
      offset: String(page * PAGE_SIZE),
    };
    if (status) params.status = status;
    if (role) params.role = role;
    if (region) params.region = region;

    Promise.all([api.traceSummary(), api.traces(params)])
      .then(([audit, rows]) => {
        if (cancelled) return;
        setSummary(audit);
        setTraces(rows);
      })
      .catch((error) => {
        if (!cancelled) notify(error instanceof Error ? error.message : "Could not load traces.", "error");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [user?.id, status, role, region, page]);

  const total = summary?.traces.total ?? 0;
  const pages = Math.max(1, Math.ceil(total / PAGE_SIZE));

  return (
    <div className="page">
      <section className="page-intro">
        <div>
          <p>
            Every question persists its retrieved evidence, sufficiency score, decision, citation set and timing.
            {user?.role === "employee"
              ? " You can only see your own traces."
              : user?.role === "admin"
                ? " You can see traces for your region and department."
                : " As HR admin you can audit every trace."}
          </p>
        </div>
      </section>

      <div className="summary-grid">
        <SummaryCard label="Total questions" value={summary?.traces.total ?? 0} />
        <SummaryCard label="Answered" value={summary?.traces.answered_internal ?? 0} tone="green" />
        <SummaryCard label="Needs HR review" value={summary?.traces.needs_hr_review ?? 0} tone="violet" />
        <SummaryCard label="Insufficient" value={summary?.traces.insufficient_evidence ?? 0} tone="red" />
        <SummaryCard label="Web-assisted" value={summary?.traces.web_assisted ?? 0} tone="teal" />
        <SummaryCard label="Avg sufficiency" value={pct(summary?.traces.avg_sufficiency ?? 0)} />
        <SummaryCard label="Avg latency" value={`${Math.round(summary?.traces.avg_latency_ms ?? 0)} ms`} />
      </div>

      <div className="toolbar">
        <div className="filter-row">
          <select value={status} onChange={(event) => { setStatus(event.target.value); setPage(0); }} aria-label="Filter by status">
            <option value="">All statuses</option>
            {Object.entries(statusLabel).map(([value, label]) => (
              <option key={value} value={value}>{label}</option>
            ))}
          </select>
          <select value={role} onChange={(event) => { setRole(event.target.value); setPage(0); }} aria-label="Filter by role">
            <option value="">All roles</option>
            <option value="employee">Employee</option>
            <option value="admin">Admin</option>
            <option value="ceo">CEO</option>
            <option value="hr_admin">HR admin</option>
          </select>
          <select value={region} onChange={(event) => { setRegion(event.target.value); setPage(0); }} aria-label="Filter by region">
            <option value="">All regions</option>
            {["IN", "US", "SG", "UK"].map((item) => (
              <option key={item} value={item}>{item}</option>
            ))}
          </select>
        </div>
        <span className="muted small">{total} trace{total === 1 ? "" : "s"}</span>
      </div>

      {loading ? (
        <div className="panel"><Skeleton lines={7} /></div>
      ) : traces.length === 0 ? (
        <EmptyState icon={<TraceIcon size={26} />} title="No traces yet">
          Ask a question in the copilot and its full execution trace will appear here.
        </EmptyState>
      ) : (
        <>
          <div className="table-wrap">
            <table className="table table-clickable">
              <thead>
                <tr>
                  <th>When</th>
                  <th>Question</th>
                  <th>Actor</th>
                  <th>Status</th>
                  <th>Score</th>
                  <th>Latency</th>
                  <th>Web</th>
                  <th>Escalation</th>
                </tr>
              </thead>
              <tbody>
                {traces.map((trace) => (
                  <tr key={trace.id} onClick={() => setTraceId(trace.id)}>
                    <td className="nowrap">{formatDate(trace.created_at)}</td>
                    <td className="question-cell">{trace.question}</td>
                    <td className="nowrap">
                      <div>{trace.user_id}</div>
                      <div className="muted small">{trace.user_role} · {trace.user_region}</div>
                    </td>
                    <td><StatusBadge status={trace.status} /></td>
                    <td className="mono">{trace.sufficiency_score.toFixed(2)}</td>
                    <td className="nowrap">{trace.latency_ms} ms</td>
                    <td>{trace.web_used ? <span className="pill pill-teal">yes</span> : <span className="muted small">no</span>}</td>
                    <td className="mono small">{trace.escalation_id ? trace.escalation_id : "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <div className="pagination">
            <button type="button" className="small-button" disabled={page === 0} onClick={() => setPage((p) => Math.max(0, p - 1))}>
              Previous
            </button>
            <span className="muted small">Page {page + 1} of {pages}</span>
            <button
              type="button"
              className="small-button"
              disabled={page + 1 >= pages}
              onClick={() => setPage((p) => p + 1)}
            >
              Next
            </button>
          </div>
        </>
      )}

      <TraceDrawer traceId={traceId} onClose={() => setTraceId(null)} />
    </div>
  );
}

function SummaryCard({ label, value, tone = "slate" }: { label: string; value: number | string; tone?: string }) {
  return (
    <div className={`summary-card summary-${tone}`}>
      <span className="summary-value">{value}</span>
      <span className="summary-label">{label}</span>
    </div>
  );
}
