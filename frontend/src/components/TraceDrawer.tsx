import { useEffect, useState } from "react";
import { api, formatDate, pct, type Trace } from "../api";
import { useDemo } from "../state";
import { CloseIcon } from "./Icons";
import { CitationCard } from "./CitationCard";
import { ScoreMeter, Skeleton, StatusBadge } from "./ui";

export function TraceDrawer({ traceId, onClose }: { traceId: string | null; onClose: () => void }) {
  const { user } = useDemo();
  const [trace, setTrace] = useState<Trace | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (!traceId || !user) return;
    let cancelled = false;
    setLoading(true);
    setError(null);
    setTrace(null);
    api
      .trace(user.id, traceId)
      .then((data) => {
        if (!cancelled) setTrace(data);
      })
      .catch((err) => {
        if (!cancelled) setError(err instanceof Error ? err.message : "Could not load trace.");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [traceId, user?.id]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (!traceId) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") onClose();
    };
    document.addEventListener("keydown", onKey);
    document.body.classList.add("drawer-open");
    return () => {
      document.removeEventListener("keydown", onKey);
      document.body.classList.remove("drawer-open");
    };
  }, [traceId, onClose]);

  if (!traceId) return null;

  return (
    <div className="drawer-overlay" onClick={onClose} role="presentation">
      <aside className="drawer" onClick={(event) => event.stopPropagation()} aria-label="Execution trace">
        <header className="drawer-head">
          <div>
            <span className="eyebrow">Execution trace</span>
            <h2>{trace ? trace.question : "Loading trace…"}</h2>
            <span className="mono muted small">{traceId}</span>
          </div>
          <button type="button" className="icon-button" onClick={onClose} aria-label="Close trace">
            <CloseIcon />
          </button>
        </header>

        <div className="drawer-body">
          {loading && <Skeleton lines={8} />}
          {error && <div className="alert alert-error">{error}</div>}
          {trace && (
            <>
              <div className="drawer-topline">
                <StatusBadge status={trace.status} />
                <span className="muted small">
                  {trace.user_id} · {trace.user_role} · {trace.user_region} · {formatDate(trace.created_at)}
                </span>
              </div>

              <section className="panel">
                <h3 className="panel-title">Sufficiency gate</h3>
                <ScoreMeter
                  sufficiency={{
                    score: trace.sufficiency_score,
                    label:
                      trace.sufficiency_score >= 0.7
                        ? "HIGH"
                        : trace.sufficiency_score >= 0.5
                          ? "MEDIUM"
                          : "LOW",
                    coverage: trace.coverage,
                    confidence: trace.confidence,
                    authority: trace.authority,
                    contradiction_penalty: trace.contradiction_penalty,
                    threshold: trace.threshold_used,
                    explanation: trace.decision_reason,
                    evidence_ids: [],
                    missing_terms: [],
                    contradiction: trace.contradiction_penalty > 0,
                  }}
                />
                <p className="muted small">{trace.decision_reason}</p>
              </section>

              <section className="panel">
                <h3 className="panel-title">Answer</h3>
                <p className="trace-answer">{trace.answer || "No answer was generated."}</p>
                {trace.citations.length > 0 && (
                  <div className="stack-sm">
                    {trace.citations.map((citation) => (
                      <CitationCard key={citation.chunk_id} citation={citation} />
                    ))}
                  </div>
                )}
              </section>

              <section className="panel">
                <h3 className="panel-title">Timeline</h3>
                <ol className="timeline">
                  {trace.events.map((event, index) => (
                    <li key={`${event.stage}-${index}`} className={`timeline-item evt-${event.status}`}>
                      <span className="timeline-dot" />
                      <div className="timeline-body">
                        <div className="timeline-head">
                          <strong>{event.stage.replaceAll("_", " ")}</strong>
                          <span className={`pill pill-${event.status === "ok" ? "green" : event.status === "blocked" || event.status === "empty" ? "red" : "slate"}`}>
                            {event.status}
                          </span>
                          <span className="muted small">{event.duration_ms} ms</span>
                        </div>
                        <p>{event.summary}</p>
                        {event.detail && (
                          <details className="detail-block">
                            <summary>Payload</summary>
                            <pre>{JSON.stringify(event.detail, null, 2)}</pre>
                          </details>
                        )}
                      </div>
                    </li>
                  ))}
                </ol>
              </section>

              <section className="panel">
                <h3 className="panel-title">Retrieved evidence ({trace.evidence.length})</h3>
                <div className="stack-sm">
                  {trace.evidence.map((item) => (
                    <div key={item.chunk_id} className="evidence-card">
                      <div className="evidence-head">
                        <strong>{item.title}</strong>
                        <span className="pill pill-slate">{item.region}</span>
                      </div>
                      <div className="muted small">
                        {item.section ?? "No section"} · v{item.version ?? "—"} · coverage{" "}
                        {pct(item.term_coverage ?? 0)}
                      </div>
                      <p className="evidence-snippet">{item.snippet}</p>
                    </div>
                  ))}
                  {trace.evidence.length === 0 && <p className="muted">No authorized evidence was retrieved.</p>}
                </div>
              </section>

              <section className="panel">
                <h3 className="panel-title">Timings</h3>
                <div className="timing-grid">
                  {Object.entries(trace.timings).map(([key, value]) => (
                    <div key={key} className="timing-cell">
                      <span className="muted small">{key.replaceAll("_", " ")}</span>
                      <strong>{value} ms</strong>
                    </div>
                  ))}
                </div>
                {trace.escalation_id && (
                  <p className="small muted">
                    Escalation <span className="mono">{trace.escalation_id}</span>
                  </p>
                )}
              </section>
            </>
          )}
        </div>
      </aside>
    </div>
  );
}
