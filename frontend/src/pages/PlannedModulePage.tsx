import { PageHeader, Panel, StatusBadge } from "../components/ui";

const INFRA_LIMITATION_ITEMS = [
  {
    module: "PostgreSQL 16 Integration Verification",
    status: "DOCUMENTED",
    scope:
      "Alembic migrations 0001–0005, isolated multi-schema routing, concurrency checks, and CI workflows are committed (.github/workflows/ci.yml); runtime execution requires a PostgreSQL 16 host or GitHub Actions CI (skipped on SQLite local workstation).",
  },
  {
    module: "Full Official OpenTelemetry Demo (Docker Compose)",
    status: "DOCUMENTED",
    scope:
      "Conformant OTLP/HTTP JSON & Protobuf ingestion (traces, metrics, logs) and the standalone official SDK app (scripts/independent_otel_app.py) are runtime-verified locally; full Docker Compose deployment profiles (core, simulator, observability, otel-demo, full) are documented in docs/deployment.md.",
  },
  {
    module: "External LLM Provider Key Integration",
    status: "OPTIONAL",
    scope:
      "Backend OpenAI-compatible provider adapter operates automatically when AI_PROVIDER and AI_API_KEY are configured; without keys, PulseQL operates transparently via its deterministic AST compiler and non-LLM rule mapper.",
  },
];

export function PlannedModulePage() {
  return (
    <div className="space-y-5">
      <PageHeader
        title="Environment & Infrastructure Status"
        subtitle="All Phase 3 enterprise modules (Command Centre, Simulation Lab, Observability, Topology, Processes, Incidents, Problems, Changes, Runbooks, PulseQL, Analytics, Audit, and RBAC) are live. Items below reflect external infrastructure deferred in Dockerless local mode."
      />

      <Panel
        title="External Infrastructure & Optional Integrations"
        subtitle="Honest local environment boundaries (8 GB Windows SQLite Sandbox)"
      >
        <div className="space-y-3">
          {INFRA_LIMITATION_ITEMS.map((item) => (
            <div
              key={item.module}
              className="pt-subcard flex flex-wrap items-center justify-between gap-3 p-4"
            >
              <div className="max-w-3xl">
                <div className="text-[15px] font-semibold">{item.module}</div>
                <div className="mt-1 text-[13px]" style={{ color: "var(--pt-text-muted)" }}>
                  {item.scope}
                </div>
              </div>
              <StatusBadge status={item.status} />
            </div>
          ))}
        </div>
      </Panel>
    </div>
  );
}
