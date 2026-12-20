import { Panel, StatusBadge } from "../components/ui";

const INFRA_LIMITATION_ITEMS = [
  {
    module: "PostgreSQL Integration Verification",
    status: "CI / Docker Ready",
    scope:
      "Alembic migrations 0001-0004 and PostgreSQL test suites are implemented; runtime execution requires a local or CI PostgreSQL 16 instance (currently skipped on SQLite dev workstation).",
  },
  {
    module: "Full Official OpenTelemetry Demo (Docker Compose)",
    status: "Documented",
    scope:
      "OTLP/HTTP JSON trace ingestion and standalone Python OTel verification (scripts/external_otel_producer.py) are runtime-verified locally; full Docker Compose upstream OTel Demo deployment is documented in docs/interoperability.md.",
  },
  {
    module: "External LLM Provider Key Integration",
    status: "Optional",
    scope:
      "Server-side LLM provider abstraction operates automatically when AI_PROVIDER and AI_API_KEY are configured; without keys, PulseQL operates transparently via direct DSL and deterministic non-LLM rule mapping.",
  },
];

export function PlannedModulePage() {
  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-3xl font-bold tracking-tight">Environment &amp; Infrastructure Status</h1>
        <p className="mt-1 text-base" style={{ color: "var(--pt-text-muted)" }}>
          All core Phase 2 enterprise modules (Incidents, Problems, Changes, Runbooks, PulseQL, Benchmarks, SLOs, and Analytics) are live. Items below reflect external infrastructure deferred in Dockerless local mode.
        </p>
      </div>

      <Panel
        title="External Infrastructure & Optional Integrations"
        subtitle="Honest local environment boundaries (8 GB Windows SQLite Sandbox)"
      >
        <div className="space-y-3 text-base">
          {INFRA_LIMITATION_ITEMS.map((item) => (
            <div
              key={item.module}
              className="flex flex-wrap items-center justify-between gap-3 rounded-md border p-4"
              style={{ backgroundColor: "var(--pt-bg)", borderColor: "var(--pt-border)" }}
            >
              <div className="max-w-3xl">
                <div className="text-lg font-semibold">{item.module}</div>
                <div className="mt-1 text-sm" style={{ color: "var(--pt-text-muted)" }}>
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
