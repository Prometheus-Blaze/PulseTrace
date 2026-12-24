import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Activity, Database, RefreshCw, ShieldCheck } from "lucide-react";
import { DataTable, type DataTableColumn } from "../components/DataTable";
import { useToast } from "../components/Toast";
import { ErrorBanner, KpiCard, PageHeader, Panel, StatusBadge, formatTime } from "../components/ui";
import { api } from "../lib/api";
import { useAuth } from "../lib/auth";

interface IsolationRow {
  domain: string;
  scope: string;
  volume: string;
  affects_rca: string;
  notes: string;
}

interface RetentionRow {
  table: string;
  retention_days: number;
  policy: string;
}

interface InternalEventRow {
  timestamp: string;
  component: string;
  severity: string;
  message: string;
}

export function PlatformHealthPage() {
  const qc = useQueryClient();
  const { notify } = useToast();
  const { hasPermission } = useAuth();

  const healthQuery = useQuery({
    queryKey: ["platform-health"],
    queryFn: api.platformHealth,
    refetchInterval: 5000,
  });

  const selfCheckMut = useMutation({
    mutationFn: () => api.platformSelfCheck(),
    onSuccess: () => {
      notify("Isolated control-plane self-check probe recorded.");
      qc.invalidateQueries({ queryKey: ["platform-health"] });
    },
    onError: (e: Error) => notify(e.message, "err"),
  });

  const data = healthQuery.data;
  const selfMetrics = data?.self_metrics ?? {};
  const apiMetrics = selfMetrics.api ?? {};
  const pipeline = selfMetrics.telemetry_pipeline ?? {};
  const intel = selfMetrics.intelligence ?? {};
  const secAi = selfMetrics.security_and_ai ?? {};
  const isolation = data?.telemetry_isolation ?? {};
  const retention = (data?.retention_policy_days ?? {}) as Record<string, number>;

  const isolationRows: IsolationRow[] = data
    ? [
        {
          domain: "pulsetrace_internal",
          scope: "Control-plane API, DB, pipeline, intelligence, security",
          volume: `${isolation.pulsetrace_internal?.api_requests ?? 0} API reqs (in-memory ring)`,
          affects_rca: "NO",
          notes: "Strictly isolated from Northstar TelemetrySpan table.",
        },
        {
          domain: "northstar_enterprise",
          scope: "13 simulated Northstar business & core services",
          volume: `${isolation.northstar_enterprise?.span_count ?? 0} spans`,
          affects_rca: "YES",
          notes: "Primary input to anomaly detection, RCA, and SLA tracking.",
        },
        {
          domain: "external_otlp",
          scope: "External OTLP/HTTP JSON & Protobuf telemetry (ext-*)",
          volume: `${isolation.external_otlp?.span_count ?? 0} spans · ${isolation.external_otlp?.metric_samples ?? 0} metrics · ${isolation.external_otlp?.log_records ?? 0} logs`,
          affects_rca: "SEPARATED",
          notes: "Ingested via official OTLP/HTTP; prefixed ext-* for clean provenance.",
        },
      ]
    : [];

  const retentionRows: RetentionRow[] = Object.entries(retention).map(([table, days]) => ({
    table,
    retention_days: days,
    policy:
      table === "audit_events"
        ? "Immutable archive before purge (SHA-256 chain preserved)"
        : "Time-bounded cleanup via retention_service.py (dry-run default)",
  }));

  const recentEvents: InternalEventRow[] = selfMetrics.recent_internal_events ?? [];

  const isoCols: DataTableColumn<IsolationRow>[] = [
    {
      key: "domain",
      header: "Telemetry Domain",
      minWidth: 190,
      render: (r) => <span className="font-mono font-bold">{r.domain}</span>,
    },
    {
      key: "scope",
      header: "Scope",
      minWidth: 260,
      render: (r) => r.scope,
    },
    {
      key: "volume",
      header: "Observed Volume",
      minWidth: 230,
      render: (r) => <span className="font-mono text-[12.5px] tabular-nums">{r.volume}</span>,
    },
    {
      key: "affects_rca",
      header: "Feeds Northstar RCA",
      minWidth: 155,
      render: (r) => (
        <span
          className="inline-flex items-center rounded px-2 py-0.5 font-mono text-[11.5px] font-bold uppercase tracking-wide"
          style={
            r.affects_rca === "YES"
              ? { backgroundColor: "var(--pt-ok-bg)", color: "var(--pt-ok)" }
              : r.affects_rca === "NO"
                ? { backgroundColor: "var(--pt-surface-elevated)", color: "var(--pt-text-secondary)" }
                : { backgroundColor: "var(--pt-warn-bg)", color: "var(--pt-warn)" }
          }
        >
          {r.affects_rca === "NO" ? "NO · ISOLATED" : r.affects_rca}
        </span>
      ),
    },
    {
      key: "notes",
      header: "Boundary Guarantee",
      minWidth: 260,
      render: (r) => <span style={{ color: "var(--pt-text-muted)" }}>{r.notes}</span>,
    },
  ];

  const retCols: DataTableColumn<RetentionRow>[] = [
    {
      key: "table",
      header: "Record Class",
      minWidth: 200,
      render: (r) => <span className="font-mono font-semibold">{r.table}</span>,
    },
    {
      key: "retention_days",
      header: "Retention (Days)",
      align: "right",
      minWidth: 145,
      sortValue: (r) => r.retention_days,
      render: (r) => <span className="font-mono font-bold tabular-nums">{r.retention_days} d</span>,
    },
    {
      key: "policy",
      header: "Lifecycle Rule",
      minWidth: 320,
      render: (r) => <span style={{ color: "var(--pt-text-muted)" }}>{r.policy}</span>,
    },
  ];

  const eventCols: DataTableColumn<InternalEventRow>[] = [
    {
      key: "timestamp",
      header: "Timestamp",
      minWidth: 165,
      render: (r) => (
        <span className="font-mono text-[12px]" style={{ color: "var(--pt-text-muted)" }}>
          {formatTime(r.timestamp)}
        </span>
      ),
    },
    {
      key: "component",
      header: "Component",
      minWidth: 165,
      render: (r) => <span className="font-mono font-semibold">{r.component}</span>,
    },
    {
      key: "severity",
      header: "Severity",
      minWidth: 115,
      render: (r) => <StatusBadge status={r.severity} />,
    },
    {
      key: "message",
      header: "Message",
      minWidth: 280,
      render: (r) => r.message,
    },
  ];

  return (
    <div className="space-y-5">
      <PageHeader
        title="Platform Health & Self-Observability"
        subtitle="Checks if PulseTrace itself is running fast and healthy — kept separate from Northstar data so it never triggers fake alerts."
        actions={
          <>
            <button
              type="button"
              onClick={() => healthQuery.refetch()}
              className="pt-btn pt-btn-secondary"
            >
              <RefreshCw size={15} /> Refresh
            </button>
            {hasPermission("simulation:control") && data?.environment !== "production" ? (
              <button
                type="button"
                onClick={() => selfCheckMut.mutate()}
                disabled={selfCheckMut.isPending}
                className="pt-btn pt-btn-primary"
              >
                <Activity size={15} />
                {selfCheckMut.isPending ? "Running Probe..." : "Run Self-Check Probe"}
              </button>
            ) : null}
          </>
        }
      />

      {healthQuery.error ? <ErrorBanner message={(healthQuery.error as Error).message} /> : null}

      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        <KpiCard
          label="Control-Plane Status"
          value={data?.status ?? "—"}
          hint={`v${data?.version ?? "1.0.0"} · ${data?.environment ?? "—"}`}
          tone={data?.status === "OPERATIONAL" ? "ok" : "err"}
        />
        <KpiCard
          label="API Latency (p50 / p95 / p99)"
          value={`${apiMetrics.p95_ms ?? 0} ms`}
          hint={`p50 ${apiMetrics.p50_ms ?? 0} · p99 ${apiMetrics.p99_ms ?? 0} (n=${apiMetrics.total_requests ?? 0})`}
        />
        <KpiCard
          label="Database Ping & Dialect"
          value={`${data?.database?.ping_ms ?? "—"} ms`}
          hint={`${data?.database?.dialect ?? "—"} · ${data?.database?.ready ? "READY" : "DOWN"}`}
          tone={data?.database?.ready ? "ok" : "err"}
        />
        <KpiCard
          label="API 5xx Error Rate"
          value={`${(((apiMetrics.error_rate_5xx ?? 0) as number) * 100).toFixed(2)}%`}
          hint={`${apiMetrics.errors_5xx ?? 0} errors / ${apiMetrics.total_requests ?? 0} reqs`}
          tone={(apiMetrics.error_rate_5xx ?? 0) > 0.05 ? "err" : "ok"}
        />
        <KpiCard
          label="Rate Limiter Backend"
          value={data?.rate_limiter?.backend ?? "—"}
          hint={data?.rate_limiter?.redis_configured ? "REDIS_URL configured" : "Local in-memory (dev)"}
        />
        <KpiCard
          label="AI Provider Mode"
          value={data?.ai_provider?.mode === "live_llm" ? "Live LLM" : "Fallback"}
          hint={`provider=${data?.ai_provider?.provider ?? "disabled"}`}
        />
        <KpiCard
          label="Telemetry Pipeline"
          value={`${pipeline.received ?? 0}`}
          hint={`exported ${pipeline.exported ?? 0} · dropped ${pipeline.dropped ?? 0}`}
          tone={(pipeline.dropped ?? 0) > 0 ? "warn" : "ok"}
        />
        <KpiCard
          label="Security & AI Events"
          value={`${secAi.auth_failures ?? 0} / ${intel.pulseql_blocked ?? 0}`}
          hint={`auth failures / blocked PulseQL · AI calls ${secAi.ai_calls ?? 0}`}
        />
      </div>

      <Panel
        title="Three-Domain Telemetry Isolation"
        subtitle="PulseTrace's own stats stay separate so they never pollute Northstar's incident detection or root-cause rankings"
      >
        <DataTable
          data={isolationRows}
          columns={isoCols}
          rowKey={(r) => r.domain}
          paginate={false}
          ariaLabel="Telemetry Domain Isolation"
        />
      </Panel>

      <div className="grid gap-5 xl:grid-cols-2">
        <Panel
          title="Internal Intelligence & Compiler Latencies"
          subtitle="Rolling in-memory durations captured inside the PulseTrace backend"
        >
          <div className="grid grid-cols-2 gap-3 text-[13px]">
            <div className="pt-subcard p-3">
              <div className="font-mono text-[12px]" style={{ color: "var(--pt-text-muted)" }}>
                Anomaly Detection (p95)
              </div>
              <div className="mt-1 font-mono text-[18px] font-bold tabular-nums">
                {intel.detection_p95_ms ?? 0} ms
              </div>
              <div className="font-mono text-[12px]" style={{ color: "var(--pt-text-muted)" }}>
                runs: {intel.detection_runs ?? 0}
              </div>
            </div>
            <div className="pt-subcard p-3">
              <div className="font-mono text-[12px]" style={{ color: "var(--pt-text-muted)" }}>
                Root-Cause Analysis (p95)
              </div>
              <div className="mt-1 font-mono text-[18px] font-bold tabular-nums">
                {intel.rca_p95_ms ?? 0} ms
              </div>
              <div className="font-mono text-[12px]" style={{ color: "var(--pt-text-muted)" }}>
                runs: {intel.rca_runs ?? 0}
              </div>
            </div>
            <div className="pt-subcard p-3">
              <div className="font-mono text-[12px]" style={{ color: "var(--pt-text-muted)" }}>
                PulseQL Executions (p95)
              </div>
              <div className="mt-1 font-mono text-[18px] font-bold tabular-nums">
                {intel.pulseql_p95_ms ?? 0} ms
              </div>
              <div className="font-mono text-[12px]" style={{ color: "var(--pt-text-muted)" }}>
                runs: {intel.pulseql_executions ?? 0} · blocked: {intel.pulseql_blocked ?? 0}
              </div>
            </div>
            <div className="pt-subcard p-3">
              <div className="font-mono text-[12px]" style={{ color: "var(--pt-text-muted)" }}>
                OTLP / Pipeline Backlog
              </div>
              <div className="mt-1 font-mono text-[18px] font-bold tabular-nums">
                {pipeline.queue_backlog ?? 0}
              </div>
              <div className="font-mono text-[12px]" style={{ color: "var(--pt-text-muted)" }}>
                dropped: {pipeline.dropped ?? 0}
              </div>
            </div>
          </div>
          <div
            className="mt-3 flex items-center gap-2 text-[12.5px]"
            style={{ color: "var(--pt-text-muted)" }}
          >
            <ShieldCheck size={15} aria-hidden="true" />
            <span>
              Auth failures: {secAi.auth_failures ?? 0} · AI failures: {secAi.ai_failures ?? 0} ·
              Worker failures: {secAi.background_worker_failures ?? 0}
            </span>
          </div>
        </Panel>

        <Panel
          title="Configured Data Retention Policies"
          subtitle="Immutable audit logs require archival verification before any purge"
        >
          <DataTable
            data={retentionRows}
            columns={retCols}
            rowKey={(r) => r.table}
            paginate={false}
            ariaLabel="Data retention policies"
          />
        </Panel>
      </div>

      <Panel
        title="Recent Internal Control-Plane Events"
        subtitle="Bounded in-memory diagnostic ring buffer (no secrets or Northstar spans stored)"
      >
        <DataTable
          data={recentEvents}
          columns={eventCols}
          rowKey={(r, i) => `${r.timestamp}-${i}`}
          emptyTitle="No internal warnings or probes recorded"
          emptyDescription="Healthy operation — run the sandbox Self-Check Probe above to verify internal event capture."
          paginate={false}
          ariaLabel="Recent internal events"
        />
      </Panel>
      <div
        className="flex items-center gap-2 text-[12.5px]"
        style={{ color: "var(--pt-text-muted)" }}
      >
        <Database size={14} aria-hidden="true" />
        <span>
          Platform metrics reflect live control-plane execution in this process; PostgreSQL, Redis,
          and external Docker deployments run under their own runtime telemetry profiles.
        </span>
      </div>
    </div>
  );
}
