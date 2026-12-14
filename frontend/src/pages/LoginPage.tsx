import { useState, type FormEvent } from "react";
import { REGIONS, type Region } from "../api";
import { ArrowIcon, ShieldIcon, SparkIcon } from "../components/Icons";
import { useAuth } from "../state";

const DEMO_ACCOUNTS = [
  { label: "Employee · India", email: "aarav.sharma@example.com", role: "Employee" },
  { label: "Admin · India", email: "maya.iyer@example.com", role: "Admin" },
  { label: "HR Admin · India", email: "priya.nair@example.com", role: "HR Admin" },
  { label: "CEO · Global", email: "rohan.mehta@example.com", role: "CEO" },
];

const REGISTRATION_REGIONS = REGIONS.filter((region): region is Exclude<Region, "GLOBAL"> => region !== "GLOBAL");

export function LoginPage() {
  const { login, register, health, error } = useAuth();
  const [mode, setMode] = useState<"login" | "register">("login");
  const [email, setEmail] = useState("aarav.sharma@example.com");
  const [password, setPassword] = useState("Demo@1234");
  const [name, setName] = useState("");
  const [department, setDepartment] = useState("General");
  const [region, setRegion] = useState<Exclude<Region, "GLOBAL">>("IN");
  const [pending, setPending] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setPending(true);
    setFormError(null);
    try {
      if (mode === "login") {
        await login({ email, password });
      } else {
        await register({ name, email, password, region, department });
      }
    } catch (err) {
      setFormError(err instanceof Error ? err.message : "Authentication failed.");
    } finally {
      setPending(false);
    }
  }

  function chooseDemo(demoEmail: string) {
    setMode("login");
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
            <span>Sessions are server-side; sensitive questions route to a human.</span>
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
          <div className="auth-tabs">
            <button
              type="button"
              className={`auth-tab ${mode === "login" ? "active" : ""}`}
              onClick={() => {
                setMode("login");
                setFormError(null);
              }}
            >
              Sign in
            </button>
            <button
              type="button"
              className={`auth-tab ${mode === "register" ? "active" : ""}`}
              onClick={() => {
                setMode("register");
                setFormError(null);
              }}
            >
              Create account
            </button>
          </div>

          <div className="auth-card-head">
            <h2>{mode === "login" ? "Welcome back" : "Join the workspace"}</h2>
            <p>
              {mode === "login"
                ? "Use your work email and password to start a secure session."
                : "Self-registration creates an employee account in your local region."}
            </p>
          </div>

          <form className="auth-form" onSubmit={submit}>
            {mode === "register" && (
              <label className="field">
                <span>Full name</span>
                <input
                  value={name}
                  onChange={(event) => setName(event.target.value)}
                  minLength={2}
                  maxLength={120}
                  placeholder="Aarav Sharma"
                  autoComplete="name"
                  required
                />
              </label>
            )}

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
                minLength={mode === "register" ? 8 : 1}
                maxLength={256}
                placeholder={mode === "register" ? "At least 8 characters" : "Your password"}
                autoComplete={mode === "login" ? "current-password" : "new-password"}
                required
              />
            </label>

            {mode === "register" && (
              <div className="auth-form-row">
                <label className="field">
                  <span>Region</span>
                  <select
                    value={region}
                    onChange={(event) => setRegion(event.target.value as Exclude<Region, "GLOBAL">)}
                  >
                    {REGISTRATION_REGIONS.map((item) => (
                      <option key={item} value={item}>
                        {item}
                      </option>
                    ))}
                  </select>
                </label>
                <label className="field">
                  <span>Department</span>
                  <input
                    value={department}
                    onChange={(event) => setDepartment(event.target.value)}
                    minLength={2}
                    maxLength={80}
                    placeholder="People Operations"
                    required
                  />
                </label>
              </div>
            )}

            {(formError || error) && <div className="alert alert-error">{formError ?? error}</div>}

            <button type="submit" className="primary-button auth-submit" disabled={pending}>
              {pending ? "Please wait…" : mode === "login" ? "Sign in" : "Create employee account"}
              {!pending && <ArrowIcon size={17} />}
            </button>
          </form>

          {mode === "login" && (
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
          )}

          <p className="auth-footnote">
            {mode === "login"
              ? "Sessions expire automatically. Signing out revokes the server-side session."
              : "Registration cannot grant elevated roles. HR or the CEO can promote an account later."}
          </p>
        </div>
      </section>
    </div>
  );
}
