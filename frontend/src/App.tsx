import type { ReactNode } from "react";
import { BrowserRouter, Route, Routes } from "react-router-dom";
import { Layout } from "./components/Layout";
import { ShieldIcon } from "./components/Icons";
import { EmptyState, Skeleton } from "./components/ui";
import { ChatPage } from "./pages/ChatPage";
import { DocumentsPage } from "./pages/DocumentsPage";
import { EscalationsPage } from "./pages/EscalationsPage";
import { SettingsPage } from "./pages/SettingsPage";
import { TracesPage } from "./pages/TracesPage";
import { DemoProvider, ToastProvider, useDemo } from "./state";

function RequireHr({ children }: { children: ReactNode }) {
  const { user, loading } = useDemo();
  if (loading) {
    return (
      <div className="page">
        <div className="panel"><Skeleton lines={6} /></div>
      </div>
    );
  }
  if (user?.role !== "hr_admin") {
    return (
      <div className="page">
        <EmptyState icon={<ShieldIcon size={26} />} title="HR admins only">
          The review queue contains sensitive employee questions. Switch the demo identity to Priya Nair
          (HR Admin) in the sidebar to continue.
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

export default function App() {
  return (
    <DemoProvider>
      <ToastProvider>
        <BrowserRouter>
          <Routes>
            <Route element={<Layout />}>
              <Route index element={<ChatPage />} />
              <Route path="documents" element={<DocumentsPage />} />
              <Route path="traces" element={<TracesPage />} />
              <Route
                path="escalations"
                element={
                  <RequireHr>
                    <EscalationsPage />
                  </RequireHr>
                }
              />
              <Route path="settings" element={<SettingsPage />} />
              <Route path="*" element={<NotFound />} />
            </Route>
          </Routes>
        </BrowserRouter>
      </ToastProvider>
    </DemoProvider>
  );
}
