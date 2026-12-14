import type { ReactNode } from "react";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { Layout } from "./components/Layout";
import { ShieldIcon } from "./components/Icons";
import { EmptyState, Skeleton } from "./components/ui";
import { ChatPage } from "./pages/ChatPage";
import { DocumentsPage } from "./pages/DocumentsPage";
import { EscalationsPage } from "./pages/EscalationsPage";
import { ExecutivePage } from "./pages/ExecutivePage";
import { LoginPage } from "./pages/LoginPage";
import { SettingsPage } from "./pages/SettingsPage";
import { TeamPage } from "./pages/TeamPage";
import { TracesPage } from "./pages/TracesPage";
import { AuthProvider, ToastProvider, useAuth } from "./state";

const ROLE_LABEL: Record<string, string> = {
  employee: "Employee",
  admin: "Admin",
  hr_admin: "HR Admin",
  ceo: "CEO",
};

function AccessDenied() {
  const { user } = useAuth();
  return (
    <div className="page">
      <EmptyState icon={<ShieldIcon size={26} />} title="Access denied">
        Your role ({user ? ROLE_LABEL[user.role] ?? user.role : "unknown"}) does not have permission to view
        this area. Server-side authorization applies even if a link is visited directly.
      </EmptyState>
    </div>
  );
}

function RequireRole({ roles, children }: { roles: string[]; children: ReactNode }) {
  const { user } = useAuth();
  if (!user || !roles.includes(user.role)) return <AccessDenied />;
  return <>{children}</>;
}

function HomeRoute() {
  const { user } = useAuth();
  if (user?.role === "ceo") return <Navigate to="/executive" replace />;
  return <ChatPage />;
}

function NotFound() {
  return (
    <div className="page">
      <EmptyState icon={<ShieldIcon size={26} />} title="Page not found">
        Use the sidebar to return to the copilot.
      </EmptyState>
    </div>
  );
}

function AppRoutes() {
  const { user, loading } = useAuth();

  if (loading) {
    return (
      <div className="auth-loading">
        <div className="auth-loading-card">
          <ShieldIcon size={28} />
          <strong>Loading HR Copilot…</strong>
          <Skeleton lines={3} />
        </div>
      </div>
    );
  }

  if (!user) return <LoginPage />;

  return (
    <BrowserRouter>
      <Routes>
        <Route element={<Layout />}>
          <Route index element={<HomeRoute />} />
          <Route
            path="documents"
            element={
              <RequireRole roles={["employee", "admin", "hr_admin"]}>
                <DocumentsPage />
              </RequireRole>
            }
          />
          <Route
            path="traces"
            element={
              <RequireRole roles={["admin", "hr_admin"]}>
                <TracesPage />
              </RequireRole>
            }
          />
          <Route
            path="escalations"
            element={
              <RequireRole roles={["hr_admin"]}>
                <EscalationsPage />
              </RequireRole>
            }
          />
          <Route
            path="settings"
            element={
              <RequireRole roles={["admin"]}>
                <SettingsPage />
              </RequireRole>
            }
          />
          <Route
            path="team"
            element={
              <RequireRole roles={["admin", "hr_admin"]}>
                <TeamPage />
              </RequireRole>
            }
          />
          <Route
            path="executive"
            element={
              <RequireRole roles={["ceo"]}>
                <ExecutivePage />
              </RequireRole>
            }
          />
          <Route path="*" element={<NotFound />} />
        </Route>
      </Routes>
    </BrowserRouter>
  );
}

export default function App() {
  return (
    <AuthProvider>
      <ToastProvider>
        <AppRoutes />
      </ToastProvider>
    </AuthProvider>
  );
}
