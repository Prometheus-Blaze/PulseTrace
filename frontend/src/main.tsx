import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter, Route, Routes } from "react-router-dom";
import { AppShell } from "./components/AppShell";
import "./index.css";
import { AuditPage } from "./pages/AuditPage";
import { CmdbPage } from "./pages/CmdbPage";
import { CommandCentrePage } from "./pages/CommandCentrePage";
import { IntegrationsPage } from "./pages/IntegrationsPage";
import { JobsPage } from "./pages/JobsPage";
import { PlannedModulePage } from "./pages/PlannedModulePage";
import { ProcessesPage } from "./pages/ProcessesPage";

const queryClient = new QueryClient({
  defaultOptions: { queries: { staleTime: 5000, retry: 1 } },
});

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        <AppShell>
          <Routes>
            <Route path="/" element={<CommandCentrePage />} />
            <Route path="/processes" element={<ProcessesPage />} />
            <Route path="/cmdb" element={<CmdbPage />} />
            <Route path="/integrations" element={<IntegrationsPage />} />
            <Route path="/jobs" element={<JobsPage />} />
            <Route path="/audit" element={<AuditPage />} />
            <Route path="/planned/:moduleKey" element={<PlannedModulePage />} />
          </Routes>
        </AppShell>
      </BrowserRouter>
    </QueryClientProvider>
  </StrictMode>
);
