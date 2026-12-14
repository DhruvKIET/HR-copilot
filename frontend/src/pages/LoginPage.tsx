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

const REGISTRATION_REGIONS = REGIONS.filter(
  (region): region is Exclude<Region, "GLOBAL"> => region !== "GLOBAL",
);

type Mode = "login" | "register";

export function LoginPage() {
  const { login, register, health, error } = useAuth();
  const [mode, setMode] = useState<Mode>("login");
  const [email, setEmail] = useState("aarav.sharma@example.com");
  const [password, setPassword] = useState("Demo@1234");
  const [name, setName] = useState("");
  const [regEmail, setRegEmail] = useState("");
  const [regPassword, setRegPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [region, setRegion] = useState<Exclude<Region, "GLOBAL">>("IN");
  const [department, setDepartment] = useState("General");
  const [inviteCode, setInviteCode] = useState("");
  const [pending, setPending] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);

  const registrationEnabled = health?.registration_enabled ?? false;
  const inviteRequired = health?.registration_requires_invite ?? false;

  function switchMode(next: Mode) {
    setMode(next);
    setFormError(null);
  }

  async function submitLogin(event: FormEvent) {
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

  async function submitRegister(event: FormEvent) {
    event.preventDefault();
    if (name.trim().length < 2) {
      setFormError("Enter your full name.");
      return;
    }
    if (department.trim().length < 2) {
      setFormError("Enter a department.");
      return;
    }
    if (regPassword !== confirmPassword) {
      setFormError("Passwords do not match.");
      return;
    }
    setPending(true);
    setFormError(null);
    try {
      await register({
        name: name.trim(),
        email: regEmail.trim(),
        password: regPassword,
        region,
        department: department.trim(),
        ...(inviteRequired && inviteCode.trim() ? { invite_code: inviteCode.trim() } : {}),
      });
    } catch (err) {
      setFormError(err instanceof Error ? err.message : "Could not create the account.");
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
          {registrationEnabled && (
            <div className="auth-tabs" role="tablist" aria-label="Authentication mode">
              <button
                type="button"
                role="tab"
                aria-selected={mode === "login"}
                className={`auth-tab ${mode === "login" ? "active" : ""}`}
                onClick={() => switchMode("login")}
              >
                Sign in
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={mode === "register"}
                className={`auth-tab ${mode === "register" ? "active" : ""}`}
                onClick={() => switchMode("register")}
              >
                Create account
              </button>
            </div>
          )}

          <div className="auth-card-head">
            <h2>{mode === "register" ? "Create your account" : "Welcome back"}</h2>
            <p>
              {mode === "register"
                ? "New accounts start as Employee and are scoped to the region you choose. An Admin can update your role later."
                : "Use your work email and password. Accounts are provisioned by an administrator or created here."}
            </p>
          </div>

          {mode === "login" ? (
            <form className="auth-form" onSubmit={submitLogin}>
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
                  maxLength={72}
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
          ) : (
            <form className="auth-form" onSubmit={submitRegister}>
              <label className="field">
                <span>Full name</span>
                <input
                  type="text"
                  value={name}
                  onChange={(event) => setName(event.target.value)}
                  placeholder="Jordan Lee"
                  autoComplete="name"
                  minLength={2}
                  maxLength={120}
                  required
                />
              </label>

              <label className="field">
                <span>Work email</span>
                <input
                  type="email"
                  value={regEmail}
                  onChange={(event) => setRegEmail(event.target.value)}
                  placeholder="you@company.com"
                  autoComplete="email"
                  required
                />
              </label>

              <div className="auth-form-row">
                <label className="field">
                  <span>Region</span>
                  <select
                    value={region}
                    onChange={(event) => setRegion(event.target.value as Exclude<Region, "GLOBAL">)}
                    required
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
                    type="text"
                    value={department}
                    onChange={(event) => setDepartment(event.target.value)}
                    placeholder="General"
                    minLength={2}
                    maxLength={80}
                    required
                  />
                </label>
              </div>

              <label className="field">
                <span>Password</span>
                <input
                  type="password"
                  value={regPassword}
                  onChange={(event) => setRegPassword(event.target.value)}
                  placeholder="At least 8 characters"
                  autoComplete="new-password"
                  minLength={8}
                  maxLength={72}
                  required
                />
              </label>

              <label className="field">
                <span>Confirm password</span>
                <input
                  type="password"
                  value={confirmPassword}
                  onChange={(event) => setConfirmPassword(event.target.value)}
                  placeholder="Repeat your password"
                  autoComplete="new-password"
                  minLength={8}
                  maxLength={72}
                  required
                />
              </label>

              {inviteRequired && (
                <label className="field">
                  <span>Invite code</span>
                  <input
                    type="text"
                    value={inviteCode}
                    onChange={(event) => setInviteCode(event.target.value)}
                    placeholder="Provided by your administrator"
                    autoComplete="off"
                    maxLength={128}
                    required
                  />
                </label>
              )}

              {(formError || error) && <div className="alert alert-error">{formError ?? error}</div>}

              <button type="submit" className="primary-button auth-submit" disabled={pending}>
                {pending ? "Creating account…" : "Create account"}
                {!pending && <ArrowIcon size={17} />}
              </button>
            </form>
          )}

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
            {registrationEnabled
              ? "Sessions are HttpOnly and expire automatically. New accounts are Employees until an Admin changes their role."
              : "Sessions are HttpOnly and expire automatically. Self-registration is disabled; contact an administrator for an account."}
          </p>
        </div>
      </section>
    </div>
  );
}
