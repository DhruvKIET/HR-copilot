import { useEffect, useState } from "react";
import { api, formatDate, type Escalation } from "../api";
import { InboxIcon } from "../components/Icons";
import { TraceDrawer } from "../components/TraceDrawer";
import { EmptyState, Skeleton } from "../components/ui";
import { useAuth, useToast } from "../state";

const STATUS_TONE: Record<string, string> = {
  pending: "amber",
  in_review: "violet",
  resolved: "green",
};

const CATEGORY_TONE: Record<string, string> = {
  harassment: "red",
  contradictory_sources: "violet",
  insufficient_evidence: "amber",
  web_unavailable: "slate",
  termination: "red",
  legal: "violet",
  medical: "teal",
};

export function EscalationsPage() {
  const { user } = useAuth();
  const { notify } = useToast();
  const canManage = user?.role === "hr_admin";
  const [items, setItems] = useState<Escalation[]>([]);
  const [loading, setLoading] = useState(true);
  const [filter, setFilter] = useState<string>("all");
  const [busyId, setBusyId] = useState<string | null>(null);
  const [resolveId, setResolveId] = useState<string | null>(null);
  const [note, setNote] = useState("");
  const [traceId, setTraceId] = useState<string | null>(null);

  async function load() {
    if (!user) return;
    setLoading(true);
    try {
      setItems(await api.escalations());
    } catch (error) {
      notify(error instanceof Error ? error.message : "Could not load escalations.", "error");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [user?.id]);

  async function update(id: string, status: Escalation["status"], resolutionNote?: string) {
    if (!user) return;
    setBusyId(id);
    try {
      await api.updateEscalation(id, {
        status,
        resolution_note: resolutionNote,
        ...(status !== "pending" ? { assigned_to: user.name } : {}),
      });
      notify(
        status === "resolved" ? "Escalation resolved." : status === "in_review" ? "Moved to review." : "Reopened.",
        "success",
      );
      setResolveId(null);
      setNote("");
      await load();
    } catch (error) {
      notify(error instanceof Error ? error.message : "Update failed.", "error");
    } finally {
      setBusyId(null);
    }
  }

  const filtered = filter === "all" ? items : items.filter((item) => item.status === filter);
  const counts = {
    pending: items.filter((item) => item.status === "pending").length,
    in_review: items.filter((item) => item.status === "in_review").length,
    resolved: items.filter((item) => item.status === "resolved").length,
  };

  return (
    <div className="page">
      <section className="page-intro">
        <div>
          <p>
            Sensitive, contradictory, out-of-corpus and below-threshold questions land here. The copilot never
            invents an answer for these; a human takes over.
          </p>
        </div>
      </section>

      <div className="segmented">
        {[
          { key: "all", label: `All ${items.length}` },
          { key: "pending", label: `Pending ${counts.pending}` },
          { key: "in_review", label: `In review ${counts.in_review}` },
          { key: "resolved", label: `Resolved ${counts.resolved}` },
        ].map((tab) => (
          <button
            key={tab.key}
            type="button"
            className={`segment ${filter === tab.key ? "active" : ""}`}
            onClick={() => setFilter(tab.key)}
          >
            {tab.label}
          </button>
        ))}
      </div>

      {loading ? (
        <div className="panel"><Skeleton lines={6} /></div>
      ) : filtered.length === 0 ? (
        <EmptyState icon={<InboxIcon size={26} />} title="Queue is clear">
          Questions that fail the guardrail or touch sensitive topics will appear here.
        </EmptyState>
      ) : (
        <div className="escalation-list">
          {filtered.map((item) => (
            <article key={item.id} className="escalation-card">
              <header className="escalation-head">
                <div className="row gap-sm wrap">
                  <span className={`pill pill-${CATEGORY_TONE[item.category] ?? "slate"}`}>{item.category}</span>
                  <span className={`pill pill-${STATUS_TONE[item.status] ?? "slate"}`}>{item.status.replace("_", " ")}</span>
                  <span className="muted small">{formatDate(item.created_at)}</span>
                </div>
                <span className="mono muted small">{item.id}</span>
              </header>

              <h3 className="escalation-question">{item.question}</h3>
              <p className="muted">{item.reason}</p>

              <div className="escalation-meta">
                <span>From <strong>{item.user_id}</strong></span>
                <button type="button" className="link-button" onClick={() => setTraceId(item.trace_id)}>
                  Trace {item.trace_id}
                </button>
                {item.assigned_to && <span>Assigned to <strong>{item.assigned_to}</strong></span>}
              </div>

              {item.resolution_note && (
                <div className="resolution-note">
                  <strong>Resolution:</strong> {item.resolution_note}
                </div>
              )}

              {!canManage ? (
                <p className="muted small">Read-only executive view. HR administrators manage this queue.</p>
              ) : resolveId === item.id ? (
                <div className="resolve-box">
                  <textarea
                    value={note}
                    onChange={(event) => setNote(event.target.value)}
                    placeholder="What did HR decide? This note is stored with the escalation."
                    rows={3}
                  />
                  <div className="form-actions">
                    <button
                      type="button"
                      className="primary-button"
                      disabled={busyId === item.id || note.trim().length < 3}
                      onClick={() => update(item.id, "resolved", note.trim())}
                    >
                      Save resolution
                    </button>
                    <button type="button" className="small-button" onClick={() => setResolveId(null)}>
                      Cancel
                    </button>
                  </div>
                </div>
              ) : (
                <div className="escalation-actions">
                  {item.status !== "in_review" && item.status !== "resolved" && (
                    <button
                      type="button"
                      className="small-button"
                      disabled={busyId === item.id}
                      onClick={() => update(item.id, "in_review")}
                    >
                      Start review
                    </button>
                  )}
                  {item.status !== "resolved" && (
                    <button
                      type="button"
                      className="primary-button small"
                      disabled={busyId === item.id}
                      onClick={() => {
                        setResolveId(item.id);
                        setNote("");
                      }}
                    >
                      Resolve
                    </button>
                  )}
                  {item.status === "resolved" && (
                    <button
                      type="button"
                      className="small-button"
                      disabled={busyId === item.id}
                      onClick={() => update(item.id, "in_review")}
                    >
                      Reopen
                    </button>
                  )}
                </div>
              )}
            </article>
          ))}
        </div>
      )}

      <TraceDrawer traceId={traceId} onClose={() => setTraceId(null)} />
    </div>
  );
}
