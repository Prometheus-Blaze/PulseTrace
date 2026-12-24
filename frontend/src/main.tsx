import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter, Route, Routes } from "react-router-dom";
import { AppShell } from "./components/AppShell";
import { ToastProvider } from "./components/Toast";
import "./index.css";
import { AuthProvider, useAuth } from "./lib/auth";
import { AnalyticsPage } from "./pages/AnalyticsPage";
import { AuditPage } from "./pages/AuditPage";
import { ChangesPage } from "./pages/ChangesPage";
import { CmdbPage } from "./pages/CmdbPage";
import { CommandCentrePage } from "./pages/CommandCentrePage";
import { GuidePage } from "./pages/GuidePage";
import { IncidentsPage } from "./pages/IncidentsPage";
import { IntegrationsPage } from "./pages/IntegrationsPage";
import { JobsPage } from "./pages/JobsPage";
import { LoginPage } from "./pages/LoginPage";
import { ObservabilityPage } from "./pages/ObservabilityPage";
import { PlannedModulePage } from "./pages/PlannedModulePage";
import { PlatformHealthPage } from "./pages/PlatformHealthPage";
import { ProblemsPage } from "./pages/ProblemsPage";
import { ProcessesPage } from "./pages/ProcessesPage";
import { PulseQLPage } from "./pages/PulseQLPage";
import { RunbooksPage } from "./pages/RunbooksPage";
import { SimulationLabPage } from "./pages/SimulationLabPage";
import { UsersPage } from "./pages/UsersPage";

const queryClient = new QueryClient({
  defaultOptions: { queries: { staleTime: 3000, retry: 1 } },
});

function AuthenticatedApp() {
  const { user, loading } = useAuth();
  if (loading) {
    return (
      <div
        className="flex min-h-screen items-center justify-center font-mono text-[14px]"
        style={{ backgroundColor: "var(--pt-bg)", color: "var(--pt-text-muted)" }}
      >
        Verifying PulseTrace session...
      </div>
    );
  }
  if (!user) {
    return <LoginPage />;
  }
  return (
    <AppShell>
      <Routes>
        <Route path="/" element={<CommandCentrePage />} />
        <Route path="/guide" element={<GuidePage />} />
        <Route path="/simulation-lab" element={<SimulationLabPage />} />
        <Route path="/observability" element={<ObservabilityPage />} />
        <Route path="/cmdb" element={<CmdbPage />} />
        <Route path="/processes" element={<ProcessesPage />} />
        <Route path="/incidents" element={<IncidentsPage />} />
        <Route path="/problems" element={<ProblemsPage />} />
        <Route path="/changes" element={<ChangesPage />} />
        <Route path="/runbooks" element={<RunbooksPage />} />
        <Route path="/pulseql" element={<PulseQLPage />} />
        <Route path="/analytics" element={<AnalyticsPage />} />
        <Route path="/integrations" element={<IntegrationsPage />} />
        <Route path="/jobs" element={<JobsPage />} />
        <Route path="/audit" element={<AuditPage />} />
        <Route path="/users" element={<UsersPage />} />
        <Route path="/platform-health" element={<PlatformHealthPage />} />
        <Route path="/roadmap" element={<PlannedModulePage />} />
        <Route path="/planned/:moduleKey" element={<PlannedModulePage />} />
      </Routes>
    </AppShell>
  );
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <ToastProvider>
        <AuthProvider>
          <BrowserRouter>
            <AuthenticatedApp />
          </BrowserRouter>
        </AuthProvider>
      </ToastProvider>
    </QueryClientProvider>
  </StrictMode>
);
