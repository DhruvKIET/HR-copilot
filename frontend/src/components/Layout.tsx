import { useEffect, useState } from "react";
import { NavLink, Outlet, useLocation } from "react-router-dom";
import { roleLabel } from "../api";
import { useAuth } from "../state";
import {
  ChatIcon,
  DocsIcon,
  InboxIcon,
  LogoutIcon,
  MenuIcon,
  SettingsIcon,
  ShieldIcon,
  TraceIcon,
  UsersIcon,
} from "./Icons";

const NAV = [
  { to: "/", label: "Ask Copilot", icon: ChatIcon, title: "Ask the HR Copilot", roles: ["employee", "admin", "hr_admin"] },
  { to: "/documents", label: "Documents", icon: DocsIcon, title: "Knowledge base", roles: ["employee", "admin", "hr_admin"] },
  { to: "/traces", label: "Traces", icon: TraceIcon, title: "Execution traces", roles: ["admin", "hr_admin"] },
  { to: "/escalations", label: "Escalations", icon: InboxIcon, title: "HR review queue", roles: ["hr_admin"] },
  { to: "/team", label: "Team", icon: UsersIcon, title: "Team accounts", roles: ["admin", "hr_admin"] },
  { to: "/executive", label: "Executive", icon: ShieldIcon, title: "Executive summary", roles: ["ceo"] },
  { to: "/settings", label: "Settings", icon: SettingsIcon, title: "Agent settings", roles: ["admin"] },
];

export function Layout() {
  const { user, logout, health } = useAuth();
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
          {NAV.filter((item) => !!user && item.roles.includes(user.role)).map((item) => {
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
          {user && (
            <div className="identity-card">
              <div className="identity-avatar" aria-hidden="true">
                {user.name
                  .split(" ")
                  .map((part) => part[0])
                  .slice(0, 2)
                  .join("")}
              </div>
              <div className="identity-text">
                <strong>{user.name}</strong>
                <span>{user.email}</span>
              </div>
            </div>
          )}
          {user && (
            <div className="identity-meta">
              <span className={`role-pill role-${user.role}`}>{roleLabel[user.role]}</span>
              <span>{user.region}</span>
              <span>{user.department}</span>
            </div>
          )}
          <button type="button" className="sidebar-signout" onClick={() => void logout()}>
            <LogoutIcon size={16} />
            Sign out
          </button>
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
