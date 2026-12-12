import { useEffect, useState } from "react";
import { NavLink, Outlet, useLocation } from "react-router-dom";
import { roleLabel } from "../api";
import { useDemo } from "../state";
import {
  ChatIcon,
  DocsIcon,
  InboxIcon,
  MenuIcon,
  SettingsIcon,
  ShieldIcon,
  TraceIcon,
} from "./Icons";

const NAV = [
  { to: "/", label: "Ask Copilot", icon: ChatIcon, title: "Ask the HR Copilot" },
  { to: "/documents", label: "Documents", icon: DocsIcon, title: "Knowledge base" },
  { to: "/traces", label: "Traces", icon: TraceIcon, title: "Execution traces" },
  { to: "/escalations", label: "Escalations", icon: InboxIcon, title: "HR review queue", hrOnly: true },
  { to: "/settings", label: "Settings", icon: SettingsIcon, title: "Agent settings" },
];

export function Layout() {
  const { user, users, setUserId, health } = useDemo();
  const [menuOpen, setMenuOpen] = useState(false);
  const location = useLocation();

  useEffect(() => {
    setMenuOpen(false);
  }, [location.pathname]);

  const current = NAV.find((item) => item.to === location.pathname) ?? NAV[0];
  const healthy = health?.status === "ok";

  return (
    <div className="app-shell">
      <aside className={`sidebar ${menuOpen ? "sidebar-open" : ""}`}>
        <div className="brand">
          <div className="brand-mark">
            <ShieldIcon size={22} />
          </div>
          <div>
            <div className="brand-name">HR Copilot</div>
            <div className="brand-sub">Agentic RAG</div>
          </div>
        </div>

        <nav className="nav">
          {NAV.filter((item) => !item.hrOnly || user?.role === "hr_admin").map((item) => {
            const Icon = item.icon;
            return (
              <NavLink
                key={item.to}
                to={item.to}
                end={item.to === "/"}
                className={({ isActive }) => `nav-item ${isActive ? "active" : ""}`}
              >
                <Icon size={19} />
                <span>{item.label}</span>
              </NavLink>
            );
          })}
        </nav>

        <div className="sidebar-foot">
          <label className="identity-label" htmlFor="demo-user">
            Demo identity
          </label>
          <select
            id="demo-user"
            className="identity-select"
            value={user?.id ?? ""}
            onChange={(event) => setUserId(event.target.value)}
          >
            {users.map((person) => (
              <option key={person.id} value={person.id}>
                {person.name} — {roleLabel[person.role]} · {person.region}
              </option>
            ))}
          </select>
          {user && (
            <div className="identity-meta">
              <span className={`role-pill role-${user.role}`}>{roleLabel[user.role]}</span>
              <span>{user.department}</span>
              <span>{user.tenure_months} mo tenure</span>
            </div>
          )}
          <div className={`health-line ${healthy ? "healthy" : "unhealthy"}`}>
            <span className="health-dot" />
            {healthy ? `Online · ${health?.documents} docs · ${health?.chunks} chunks` : "API unavailable"}
          </div>
        </div>
      </aside>

      {menuOpen && <div className="scrim" onClick={() => setMenuOpen(false)} role="presentation" />}

      <div className="app-main">
        <header className="topbar">
          <div className="topbar-left">
            <button
              type="button"
              className="icon-button menu-button"
              onClick={() => setMenuOpen((open) => !open)}
              aria-label="Toggle navigation"
            >
              <MenuIcon />
            </button>
            <div>
              <div className="eyebrow">Enterprise HR Copilot</div>
              <h1>{current.title}</h1>
            </div>
          </div>
          <div className="topbar-right">
            <span className="demo-chip" title="All seeded documents are synthetic demo content.">
              Synthetic demo data
            </span>
            <span className="threshold-chip">
              Guardrail ≥ {health?.threshold != null ? health.threshold.toFixed(2) : "—"}
            </span>
          </div>
        </header>

        <main className="content" key={user?.id ?? "loading"}>
          <Outlet />
        </main>
      </div>
    </div>
  );
}
