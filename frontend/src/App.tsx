import type { ReactNode } from "react";
import { BrowserRouter, Route, Routes } from "react-router-dom";
import { Layout } from "./components/Layout";
import { ShieldIcon } from "./components/Icons";
import { EmptyState, Skeleton } from "./components/ui";
import { ChatPage } from "./pages/ChatPage";
import { DocumentsPage } from "./pages/DocumentsPage";
import { EscalationsPage } from "./pages/EscalationsPage";
import { LoginPage } from "./pages/LoginPage";
import { SettingsPage } from "./pages/SettingsPage";
import { TracesPage } from "./pages/TracesPage";
import { AuthProvider, ToastProvider, useAuth } from "./state";

function RequireRole({ roles, children }: { roles: string[]; children: ReactNode }) {
  const { user } = useAuth();
  if (!user || !roles.includes(user.role)) {
    return (
      <div className="page">
        <EmptyState icon={<ShieldIcon size={26} />} title="Restricted workspace">
          This area is limited to HR administrators and the executive office. Your current role is{" "}
          {user?.role.replace("_", " ") ?? "unknown"}.
        </EmptyState>
      </div>
    );
  }
  return <>{children}</>;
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
          <Route index element={<ChatPage />} />
          <Route path="documents" element={<DocumentsPage />} />
          <Route path="traces" element={<TracesPage />} />
          <Route
            path="escalations"
            element={
              <RequireRole roles={["hr_admin", "ceo"]}>
                <EscalationsPage />
              </RequireRole>
            }
          />
          <Route path="settings" element={<SettingsPage />} />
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
