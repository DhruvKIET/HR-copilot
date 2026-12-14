import { useCallback, useEffect, useState, type FormEvent } from "react";
import {
  api,
  formatDate,
  REGIONS,
  roleLabel,
  type Role,
  type User,
} from "../api";
import { UsersIcon } from "../components/Icons";
import { EmptyState, Skeleton } from "../components/ui";
import { useAuth, useToast } from "../state";

const CREATABLE_ROLES: Role[] = ["employee", "admin", "hr_admin", "ceo"];

export function TeamPage() {
  const { user } = useAuth();
  const { notify } = useToast();
  const isAdmin = user?.role === "admin";
  const [users, setUsers] = useState<User[]>([]);
  const [loading, setLoading] = useState(true);
  const [pending, setPending] = useState(false);
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [role, setRole] = useState<Role>("employee");
  const [region, setRegion] = useState<User["region"]>("IN");
  const [department, setDepartment] = useState("General");
  const [formError, setFormError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      setUsers(await api.users());
    } catch (err) {
      notify(err instanceof Error ? err.message : "Could not load the team.", "error");
    } finally {
      setLoading(false);
    }
  }, [notify]);

  useEffect(() => {
    if (user) void load();
  }, [user?.id, load]);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setPending(true);
    setFormError(null);
    try {
      await api.createUser({
        name: name.trim(),
        email: email.trim(),
        password,
        role: isAdmin ? role : "employee",
        region,
        department: department.trim(),
      });
      setName("");
      setEmail("");
      setPassword("");
      setRole("employee");
      setDepartment("General");
      await load();
      notify("Employee account created.", "success");
    } catch (err) {
      setFormError(err instanceof Error ? err.message : "Could not create the account.");
    } finally {
      setPending(false);
    }
  }

  return (
    <div className="page">
      <div className="page-head">
        <div>
          <span className="eyebrow">
            <UsersIcon size={14} /> {isAdmin ? "Account administration" : "Employee directory"}
          </span>
          <h2>Team</h2>
          <p>
            {isAdmin
              ? "Create and inspect accounts. Role changes and deactivation remain admin-only controls."
              : "HR Admins can add Employee accounts. Privileged roles are managed by an Admin."}
          </p>
        </div>
        <span className="pill pill-slate">{users.length} accounts</span>
      </div>

      <section className="panel">
        <h3 className="panel-title">Add {isAdmin ? "account" : "employee"}</h3>
        <form onSubmit={submit}>
          <div className="form-grid">
            <label className="field">
              <span>Full name</span>
              <input
                value={name}
                onChange={(event) => setName(event.target.value)}
                minLength={2}
                maxLength={120}
                placeholder="Jordan Lee"
                required
              />
            </label>
            <label className="field">
              <span>Work email</span>
              <input
                type="email"
                value={email}
                onChange={(event) => setEmail(event.target.value)}
                placeholder="jordan.lee@example.com"
                required
              />
            </label>
            <label className="field">
              <span>Temporary password</span>
              <input
                type="password"
                value={password}
                onChange={(event) => setPassword(event.target.value)}
                minLength={8}
                maxLength={72}
                autoComplete="new-password"
                placeholder="At least 8 characters"
                required
              />
            </label>
            <label className="field">
              <span>Department</span>
              <input
                value={department}
                onChange={(event) => setDepartment(event.target.value)}
                minLength={2}
                maxLength={80}
                required
              />
            </label>
            <label className="field">
              <span>Region</span>
              <select
                value={region}
                onChange={(event) => setRegion(event.target.value as User["region"])}
              >
                {REGIONS.map((item) => (
                  <option key={item} value={item}>
                    {item}
                  </option>
                ))}
              </select>
            </label>
            <label className="field">
              <span>Role</span>
              {isAdmin ? (
                <select value={role} onChange={(event) => setRole(event.target.value as Role)}>
                  {CREATABLE_ROLES.map((item) => (
                    <option key={item} value={item}>
                      {roleLabel[item]}
                    </option>
                  ))}
                </select>
              ) : (
                <input value="Employee" disabled readOnly />
              )}
            </label>
          </div>

          {formError && <div className="alert alert-error">{formError}</div>}

          <div className="form-actions">
            <button type="submit" className="primary-button" disabled={pending}>
              {pending ? "Creating…" : "Create account"}
            </button>
            <span className="muted small">
              {isAdmin
                ? "The new user can sign in immediately with this password."
                : "New accounts are always Employees and can sign in immediately."}
            </span>
          </div>
        </form>
      </section>

      {loading ? (
        <div className="panel">
          <Skeleton lines={5} />
        </div>
      ) : users.length === 0 ? (
        <EmptyState icon={<UsersIcon size={26} />} title="No accounts yet">
          Create the first account with the form above.
        </EmptyState>
      ) : (
        <div className="table-wrap">
          <table className="table">
            <thead>
              <tr>
                <th>Name</th>
                <th>Email</th>
                <th>Role</th>
                <th>Region</th>
                <th>Department</th>
                <th>Status</th>
                <th>Last login</th>
              </tr>
            </thead>
            <tbody>
              {users.map((row) => (
                <tr key={row.id}>
                  <td>{row.name}</td>
                  <td>{row.email ?? "—"}</td>
                  <td>
                    <span className={`pill role-${row.role}`}>{roleLabel[row.role]}</span>
                  </td>
                  <td>{row.region}</td>
                  <td>{row.department}</td>
                  <td>
                    <span className={`pill ${row.is_active ? "pill-green" : "pill-amber"}`}>
                      {row.is_active ? "Active" : "Inactive"}
                    </span>
                  </td>
                  <td>{formatDate(row.last_login_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
