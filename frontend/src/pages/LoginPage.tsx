import { useState, type FormEvent } from "react";
import { ArrowIcon, ShieldIcon, SparkIcon } from "../components/Icons";
import { useAuth } from "../state";

const DEMO_ACCOUNTS = [
  { label: "Employee · India", email: "aarav.sharma@example.com", role: "Employee" },
  { label: "Admin · India", email: "maya.iyer@example.com", role: "Admin" },
  { label: "HR Admin · India", email: "priya.nair@example.com", role: "HR Admin" },
  { label: "CEO · Global", email: "rohan.mehta@example.com", role: "CEO" },
];

export function LoginPage() {
  const { login, health, error } = useAuth();
  const [email, setEmail] = useState("aarav.sharma@example.com");
  const [password, setPassword] = useState("Demo@1234");
  const [pending, setPending] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setPending(true);
    setFormError(null);
    try {
      await login({ email, password });
    } catch (err) {
      setFormError(err instanceof Error ? err.message : "Authentication failed.");
    } finally {
      setPending(false);
    }
  }

  function chooseDemo(demoEmail: string) {
    setEmail(demoEmail);
    setPassword("Demo@1234");
    setFormError(null);
  }

  return (
    <div className="auth-screen">
      <section className="auth-brand-panel">
        <div className="auth-brand">
          <div className="brand-mark auth-brand-mark">
            <ShieldIcon size={24} />
          </div>
          <div>
            <div className="brand-name">HR Copilot</div>
            <div className="brand-sub">Agentic RAG · Access-aware</div>
          </div>
        </div>

        <div className="auth-copy">
          <span className="eyebrow">
            <SparkIcon size={14} /> Grounded · governed · auditable
          </span>
          <h1>Policy answers that respect the org chart.</h1>
          <p>
            Sign in to reach the documents your role and location are permitted to see. Every answer is gated
            by evidence sufficiency, cited, and recorded in an audit trace.
          </p>
        </div>

        <div className="auth-capabilities">
          <div>
            <strong>Location-scoped retrieval</strong>
            <span>Employees and admins search their region plus global policy.</span>
          </div>
          <div>
            <strong>Four-level RBAC</strong>
            <span>Employee, admin, HR admin and CEO have deliberately different reach.</span>
          </div>
          <div>
            <strong>Accountable by default</strong>
            <span>HttpOnly sessions, server-side RBAC, and sensitive questions route to a human.</span>
          </div>
        </div>

        <div className={`auth-health ${health?.status === "ok" ? "is-healthy" : ""}`}>
          <span className="health-dot" />
          {health?.status === "ok"
            ? `API online · ${health.documents} docs · ${health.chunks} chunks`
            : "API status unavailable"}
        </div>
      </section>

      <section className="auth-form-panel">
        <div className="auth-card">
          <div className="auth-card-head">
            <h2>Welcome back</h2>
            <p>Use your work email and password. Accounts are provisioned by an administrator.</p>
          </div>

          <form className="auth-form" onSubmit={submit}>
            <label className="field">
              <span>Work email</span>
              <input
                type="email"
                value={email}
                onChange={(event) => setEmail(event.target.value)}
                placeholder="you@company.com"
                autoComplete="email"
                required
              />
            </label>

            <label className="field">
              <span>Password</span>
              <input
                type="password"
                value={password}
                onChange={(event) => setPassword(event.target.value)}
                minLength={1}
                maxLength={256}
                placeholder="Your password"
                autoComplete="current-password"
                required
              />
            </label>

            {(formError || error) && <div className="alert alert-error">{formError ?? error}</div>}

            <button type="submit" className="primary-button auth-submit" disabled={pending}>
              {pending ? "Please wait…" : "Sign in"}
              {!pending && <ArrowIcon size={17} />}
            </button>
          </form>

          <div className="demo-accounts">
            <div className="demo-accounts-head">
              <strong>Demo accounts</strong>
              <span className="muted small">Password: Demo@1234</span>
            </div>
            <div className="demo-account-grid">
              {DEMO_ACCOUNTS.map((account) => (
                <button
                  key={account.email}
                  type="button"
                  className="demo-account"
                  onClick={() => chooseDemo(account.email)}
                >
                  <span>{account.label}</span>
                  <small>{account.role}</small>
                </button>
              ))}
            </div>
          </div>

          <p className="auth-footnote">
            Sessions are HttpOnly and expire automatically. Signing out revokes the server-side session.
            Contact an administrator if you need an account.
          </p>
        </div>
      </section>
    </div>
  );
}
