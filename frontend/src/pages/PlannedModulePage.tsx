import { useParams } from "react-router-dom";
import { Panel } from "../components/ui";

const MODULE_INFO: Record<string, { title: string; phase: string; scope: string }> = {
  observability: {
    title: "Observability Explorer",
    phase: "Phase 2",
    scope: "Unified Prometheus metrics, Grafana Tempo trace waterfalls, and Grafana Loki structured logs via backend adapters.",
  },
  "scenario-lab": {
    title: "Scenario Laboratory",
    phase: "Phase 3",
    scope: "60+ structured incident definitions, 20+ isolated fault injectors with auto-recovery, and ground-truth isolated benchmarking.",
  },
  alerts: {
    title: "Alert Management Inbox",
    phase: "Phase 4",
    scope: "Deduplication, grouping, suppression, correlation, escalation, and alert-to-incident conversion.",
  },
  incidents: {
    title: "Incident Management",
    phase: "Phase 5",
    scope: "9-state lifecycle (New → Closed), P1–P4 priorities, SLA/SLO deadlines, timelines, tasks, comments, and runbooks.",
  },
  problems: {
    title: "Problem Management",
    phase: "Phase 5",
    scope: "Recurring root-cause problem records, known errors, workarounds, and corrective actions.",
  },
  changes: {
    title: "Change & Release Management",
    phase: "Phase 5",
    scope: "Change requests, risk assessments, approvals, rollback plans, and deployment hypothesis correlation.",
  },
  jobs: {
    title: "Job & Automation Monitoring",
    phase: "Phase 5",
    scope: "Scheduled job baselines, missed/delayed/overlapping executions, and retry tracking.",
  },
  integrations: {
    title: "Integration & Exception Monitoring",
    phase: "Phase 5",
    scope: "API integrations, webhooks, DLQs, duplicate detection, schema mismatches, and message tracing.",
  },
  runbooks: {
    title: "Knowledge & Runbook Management",
    phase: "Phase 5",
    scope: "Versioned SOPs, prerequisites, risk classifications, expected outcomes, and approval requirements.",
  },
  analytics: {
    title: "Analytics & Executive Reporting",
    phase: "Phase 8",
    scope: "Measured MTTD, MTTA, MTTR, SLA compliance, error budgets, change failure rates, and process disruption duration.",
  },
  pulseql: {
    title: "PulseQL AI Investigation",
    phase: "Phase 7",
    scope: "Closed typed investigation DSL (depth <= 5, allowlist, parameterised read-only execution) with evidence-first synthesis.",
  },
};

export function PlannedModulePage() {
  const { moduleKey } = useParams();
  const info = MODULE_INFO[moduleKey ?? ""] ?? {
    title: "Planned Module",
    phase: "Roadmap",
    scope: "This module is scheduled in a later milestone.",
  };
  return (
    <div className="space-y-4">
      <h1 className="text-lg font-semibold tracking-tight">{info.title}</h1>
      <Panel title={`Scheduled for ${info.phase}`} subtitle="Intentionally unpopulated — no mock charts or fake controls">
        <p className="text-xs leading-relaxed" style={{ color: "var(--pt-text-muted)" }}>
          {info.scope}
        </p>
        <p className="mt-3 text-xs" style={{ color: "var(--pt-text-muted)" }}>
          Track progress in <code className="font-mono">ROADMAP.md</code> and{" "}
          <code className="font-mono">REQUIREMENTS.md</code>.
        </p>
      </Panel>
    </div>
  );
}
