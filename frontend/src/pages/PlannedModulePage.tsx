import { Panel, StatusBadge } from "../components/ui";

const ROADMAP_ITEMS = [
  {
    module: "Problem Management",
    phase: "Phase 5",
    scope:
      "Recurring root-cause problem records, known errors, workarounds, and permanent corrective actions.",
  },
  {
    module: "Change & Release Management",
    phase: "Phase 5",
    scope:
      "Change requests, risk assessments, approvals, rollback plans, and deployment hypothesis correlation.",
  },
  {
    module: "Knowledge & Runbook Management",
    phase: "Phase 5",
    scope:
      "Versioned SOPs, prerequisites, risk classifications, expected outcomes, and approval requirements.",
  },
  {
    module: "PulseQL AI Investigation",
    phase: "Phase 7",
    scope:
      "Closed typed investigation DSL (depth <= 5, allowlist, parameterised read-only execution) with evidence-first synthesis.",
  },
  {
    module: "Executive Analytics & Reporting",
    phase: "Phase 8",
    scope:
      "Measured MTTD, MTTA, MTTR, SLA compliance, error budgets, change failure rates, and process disruption duration.",
  },
  {
    module: "Independent OTel Validation",
    phase: "Phase 9",
    scope: "External OpenTelemetry Demo ingestion and 60-scenario benchmark suite.",
  },
];

export function PlannedModulePage() {
  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-3xl font-bold tracking-tight">Platform Roadmap</h1>
        <p className="mt-1 text-base" style={{ color: "var(--pt-text-muted)" }}>
          Modules below are scheduled for upcoming engineering phases and are intentionally not represented as active features.
        </p>
      </div>

      <Panel title="Scheduled Enterprise Modules" subtitle="Honest milestone status (Objective 8)">
        <div className="space-y-3 text-base">
          {ROADMAP_ITEMS.map((item) => (
            <div
              key={item.module}
              className="flex flex-wrap items-center justify-between gap-3 rounded-md border p-4"
              style={{ backgroundColor: "var(--pt-bg)", borderColor: "var(--pt-border)" }}
            >
              <div>
                <div className="text-lg font-semibold">{item.module}</div>
                <div className="mt-1 text-sm" style={{ color: "var(--pt-text-muted)" }}>
                  {item.scope}
                </div>
              </div>
              <StatusBadge status={item.phase} />
            </div>
          ))}
        </div>
      </Panel>
    </div>
  );
}
