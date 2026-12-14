import { useEffect, useState } from "react";
import { api, formatDate, pct, type AppSettings, type AuditEvent } from "../api";
import { ShieldIcon } from "../components/Icons";
import { Skeleton } from "../components/ui";
import { useAuth, useToast } from "../state";

export function SettingsPage() {
  const { user } = useAuth();
  const { notify } = useToast();
  const [settings, setSettings] = useState<AppSettings | null>(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [threshold, setThreshold] = useState<number | null>(null);
  const [coverage, setCoverage] = useState<number | null>(null);
  const [domains, setDomains] = useState("");
  const [sensitive, setSensitive] = useState(true);
  const [redaction, setRedaction] = useState(true);
  const [audit, setAudit] = useState<AuditEvent[]>([]);

  const isAdmin = user?.role === "admin";
  const thresholdValue = threshold ?? 0;
  const coverageValue = coverage ?? 0;

  function hydrate(next: AppSettings) {
    setSettings(next);
    setThreshold(next.sufficiency_threshold);
    setCoverage(next.min_coverage_for_answer);
    setDomains(next.web_allowed_domains.join(", "));
    setSensitive(next.sensitive_escalation_enabled);
    setRedaction(next.pii_redaction_enabled);
  }

  useEffect(() => {
    if (!user) return;
    let cancelled = false;
    setLoading(true);
    api
      .settings()
      .then((next) => {
        if (!cancelled) hydrate(next);
      })
      .catch((error) => {
        if (!cancelled) notify(error instanceof Error ? error.message : "Could not load settings.", "error");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [user?.id]);

  useEffect(() => {
    if (!user || user.role !== "admin") return;
    let cancelled = false;
    api
      .audit(50)
      .then((events) => {
        if (!cancelled) setAudit(events);
      })
      .catch(() => {
        /* audit visibility is best-effort */
      });
    return () => {
      cancelled = true;
    };
  }, [user?.id, user?.role]);

  async function save() {
    if (!user || !settings || threshold == null || coverage == null) return;
    setSaving(true);
    try {
      const domainList = domains
        .split(",")
        .map((item) => item.trim())
        .filter(Boolean);
      const next = await api.updateSettings({
        sufficiency_threshold: threshold,
        min_coverage_for_answer: coverage,
        web_allowed_domains: domainList,
        sensitive_escalation_enabled: sensitive,
        pii_redaction_enabled: redaction,
      });
      hydrate(next);
      notify("Settings saved. They apply to the next question immediately.", "success");
    } catch (error) {
      notify(error instanceof Error ? error.message : "Could not save settings.", "error");
    } finally {
      setSaving(false);
    }
  }

  if (loading) {
    return (
      <div className="page">
        <div className="panel"><Skeleton lines={8} /></div>
      </div>
    );
  }

  return (
    <div className="page">
      <section className="page-intro">
        <div>
          <p>
            Runtime controls for the sufficiency gate, sensitive-topic routing, PII redaction and the allow-listed
            web fallback. {isAdmin ? "Changes apply immediately." : "Only admins can change these values."}
          </p>
        </div>
      </section>

      {!isAdmin && (
        <div className="alert alert-info">
          <ShieldIcon size={16} /> You are viewing these settings read-only as {user?.role.replace("_", " ")}.
        </div>
      )}

      <div className="settings-grid">
        <section className="panel">
          <h3 className="panel-title">Sufficiency guardrail</h3>
          <p className="muted small">
            The score blends evidence coverage, cross-passage confidence and source authority. Answers below the
            threshold are never returned directly.
          </p>

          <div className="slider-row">
            <div className="slider-head">
              <span>Answer threshold</span>
              <strong>{thresholdValue.toFixed(2)}</strong>
            </div>
            <input
              type="range"
              min={0}
              max={1}
              step={0.01}
              value={thresholdValue}
              disabled={!isAdmin}
              onChange={(event) => setThreshold(Number(event.target.value))}
            />
            <div className="muted small">Current question is answered only at or above {pct(thresholdValue)}.</div>
            {thresholdValue > 0.8 && (
              <div className="alert alert-warn">Very strict: most questions will escalate to HR review.</div>
            )}
          </div>

          <div className="slider-row">
            <div className="slider-head">
              <span>Minimum coverage</span>
              <strong>{coverageValue.toFixed(2)}</strong>
            </div>
            <input
              type="range"
              min={0}
              max={1}
              step={0.01}
              value={coverageValue}
              disabled={!isAdmin}
              onChange={(event) => setCoverage(Number(event.target.value))}
            />
            <div className="muted small">
              Independent floor: even a high blended score is blocked if the question terms are not covered.
            </div>
          </div>
        </section>

        <section className="panel">
          <h3 className="panel-title">Safety routing</h3>
          <label className="toggle-row">
            <div>
              <strong>Escalate sensitive topics</strong>
              <span className="muted small">Harassment, medical, legal and termination questions route to HR.</span>
            </div>
            <input
              type="checkbox"
              checked={sensitive}
              disabled={!isAdmin}
              onChange={(event) => setSensitive(event.target.checked)}
            />
          </label>
          <label className="toggle-row">
            <div>
              <strong>Redact PII</strong>
              <span className="muted small">Regex masks emails, phone numbers, PAN, Aadhaar, SSN and card numbers.</span>
            </div>
            <input
              type="checkbox"
              checked={redaction}
              disabled={!isAdmin}
              onChange={(event) => setRedaction(event.target.checked)}
            />
          </label>

          <h3 className="panel-title spaced">Web fallback</h3>
          <label className="field">
            <span className="field-label">Allow-listed domains</span>
            <input
              value={domains}
              disabled={!isAdmin}
              onChange={(event) => setDomains(event.target.value)}
              placeholder="gov.uk, europa.eu"
            />
            <span className="field-hint">Comma-separated. The provider must also be configured via environment.</span>
          </label>
        </section>
      </div>

      <section className="panel">
        <h3 className="panel-title">Providers</h3>
        <div className="provider-grid">
          {settings?.providers.map((provider) => (
            <div key={provider.name} className="provider-card">
              <div className="provider-head">
                <strong>{provider.name}</strong>
                <span className={`pill ${provider.configured ? "pill-green" : "pill-amber"}`}>
                  {provider.configured ? "configured" : "demo fallback"}
                </span>
              </div>
              <p className="muted small">{provider.detail}</p>
              <span className="pill pill-slate tiny">{provider.mode}</span>
            </div>
          ))}
        </div>
        <p className="muted small">{settings?.note}</p>
      </section>

      {isAdmin && (
        <div className="form-actions sticky-actions">
          <button type="button" className="primary-button" disabled={saving} onClick={save}>
            {saving ? "Saving…" : "Save settings"}
          </button>
          <button
            type="button"
            className="small-button"
            disabled={saving}
            onClick={() => settings && hydrate(settings)}
          >
            Reset
          </button>
        </div>
      )}

      <section className="panel">
        <h3 className="panel-title">Recent security & audit events</h3>
        <p className="muted small">
          Operational metadata only. Passwords, tokens, prompts and raw payloads are never recorded.
        </p>
        {audit.length === 0 ? (
          <p className="muted small">No audit events yet.</p>
        ) : (
          <div className="audit-table">
            {audit.slice(0, 25).map((event) => (
              <div key={event.id} className="audit-row">
                <span className="mono small">{formatDate(event.created_at)}</span>
                <strong>{event.event_type}</strong>
                <span className={`pill ${event.outcome === "ok" ? "pill-green" : "pill-amber"}`}>
                  {event.outcome}
                </span>
                <span className="muted small">{event.actor_user_id ?? "anonymous"}</span>
              </div>
            ))}
          </div>
        )}
      </section>

      <div className="demo-notice">
        <strong>Demo notice:</strong> {settings?.demo_notice} The sufficiency score is a transparent heuristic, not a
        calibrated probability.
      </div>
    </div>
  );
}
