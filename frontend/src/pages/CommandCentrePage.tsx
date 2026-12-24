import { useQuery } from "@tanstack/react-query";
import { AlertTriangle, ArrowRight } from "lucide-react";
import { Link } from "react-router-dom";
import { DataTable, type DataTableColumn } from "../components/DataTable";
import {
  EmptyState,
  ErrorBanner,
  KpiCard,
  PageHeader,
  Panel,
  StatusBadge,
  formatMoney,
  formatTime,
} from "../components/ui";
import { api, type AuditEvent, type ProcessTransaction, type ServiceMetricSummary } from "../lib/api";
import { useAuth } from "../lib/auth";

export function CommandCentrePage() {
  const { hasPermission } = useAuth();
  const canReadAudit = hasPermission("audit:read");
  const healthQuery = useQuery({ queryKey: ["health"], queryFn: api.health, refetchInterval: 10000 });
  const orgQuery = useQuery({ queryKey: ["org"], queryFn: api.organization, refetchInterval: 10000 });
  const metricsQuery = useQuery({
    queryKey: ["cc-metrics"],
    queryFn: () => api.telemetryMetrics(15),
    refetchInterval: 4000,
  });
  const faultsQuery = useQuery({
    queryKey: ["faults"],
    queryFn: () => api.faults(true),
    refetchInterval: 4000,
  });
  const incidentsQuery = useQuery({
    queryKey: ["incidents"],
    queryFn: () => api.incidents(),
    refetchInterval: 4000,
  });
  const alertsQuery = useQuery({
    queryKey: ["alerts"],
    queryFn: api.alerts,
    refetchInterval: 4000,
  });
  const processesQuery = useQuery({ queryKey: ["cc-procs"], queryFn: api.processes, refetchInterval: 10000 });
  const txQuery = useQuery({
    queryKey: ["o2c-tx"],
    queryFn: () => api.processTransactions("ORDER_TO_CASH"),
    refetchInterval: 6000,
  });
  const intgQuery = useQuery({
    queryKey: ["cc-intg"],
    queryFn: api.integrationMessages,
    refetchInterval: 10000,
  });
  const jobsQuery = useQuery({ queryKey: ["cc-jobs"], queryFn: api.jobRuns, refetchInterval: 10000 });
  const changesQuery = useQuery({
    queryKey: ["cc-changes"],
    queryFn: () => api.changes(),
    refetchInterval: 10000,
  });
  const auditQuery = useQuery({
    queryKey: ["cc-audit"],
    queryFn: api.auditEvents,
    refetchInterval: 10000,
    enabled: canReadAudit,
  });

  const error = healthQuery.error || orgQuery.error;
  const metrics = metricsQuery.data;
  const activeFaults = faultsQuery.data ?? [];
  const openIncidents = (incidentsQuery.data ?? []).filter(
    (i) => !["Resolved", "Closed"].includes(i.status)
  );
  const openAlerts = (alertsQuery.data ?? []).filter((a) => a.status !== "resolved");
  const procs = processesQuery.data ?? [];
  const txs = txQuery.data ?? [];
  const intgs = intgQuery.data ?? [];
  const jobs = jobsQuery.data ?? [];
  const changes = changesQuery.data ?? [];
  const audits = auditQuery.data ?? [];

  const serviceCols: DataTableColumn<ServiceMetricSummary>[] = [
    {
      key: "service_name",
      header: "Service",
      minWidth: 180,
      sortValue: (s) => s.service_name,
      render: (s) => <span className="font-mono font-semibold">{s.service_name}</span>,
    },
    {
      key: "span_count",
      header: "Spans (15m)",
      align: "right",
      minWidth: 110,
      sortValue: (s) => s.span_count,
      render: (s) => <span className="font-mono tabular-nums">{s.span_count}</span>,
    },
    {
      key: "throughput_rpm",
      header: "Throughput",
      align: "right",
      minWidth: 120,
      sortValue: (s) => s.throughput_rpm,
      render: (s) => <span className="font-mono tabular-nums">{s.throughput_rpm} rpm</span>,
    },
    {
      key: "p50_ms",
      header: "p50",
      align: "right",
      minWidth: 100,
      sortValue: (s) => s.p50_ms,
      render: (s) => <span className="font-mono tabular-nums">{s.p50_ms} ms</span>,
    },
    {
      key: "p95_ms",
      header: "p95",
      align: "right",
      minWidth: 100,
      sortValue: (s) => s.p95_ms,
      render: (s) => <span className="font-mono font-semibold tabular-nums">{s.p95_ms} ms</span>,
    },
    {
      key: "error_rate",
      header: "Error Rate",
      align: "right",
      minWidth: 110,
      sortValue: (s) => s.error_rate,
      render: (s) => (
        <span
          className="font-mono tabular-nums"
          style={{ color: s.error_rate > 0 ? "var(--pt-err)" : undefined }}
        >
          {(s.error_rate * 100).toFixed(1)}%
        </span>
      ),
    },
    {
      key: "status",
      header: "State",
      minWidth: 130,
      sortValue: (s) => s.status,
      render: (s) => <StatusBadge status={s.status} />,
    },
  ];

  const txCols: DataTableColumn<ProcessTransaction>[] = [
    {
      key: "order_id",
      header: "Order / TX ID",
      minWidth: 185,
      sortValue: (tx) => tx.order_id ?? tx.transaction_key,
      render: (tx) => (
        <Link
          to={`/processes?q=${encodeURIComponent(tx.order_id ?? tx.transaction_key)}`}
          className="font-mono font-semibold hover:underline"
          style={{ color: "var(--pt-accent)" }}
        >
          {tx.order_id ?? tx.transaction_key}
        </Link>
      ),
    },
    {
      key: "customer_ref",
      header: "Customer",
      minWidth: 140,
      sortValue: (tx) => tx.customer_ref ?? "",
      render: (tx) => tx.customer_ref ?? "—",
    },
    {
      key: "amount_cents",
      header: "Amount",
      align: "right",
      minWidth: 115,
      sortValue: (tx) => tx.amount_cents,
      render: (tx) => (
        <span className="font-mono tabular-nums">{formatMoney(tx.amount_cents, tx.currency)}</span>
      ),
    },
    {
      key: "stage",
      header: "Stage",
      minWidth: 145,
      sortValue: (tx) => tx.current_stage_code ?? "",
      render: (tx) => <span className="font-mono text-[12.5px]">{tx.current_stage_code ?? "—"}</span>,
    },
    {
      key: "status",
      header: "Status",
      minWidth: 135,
      sortValue: (tx) => tx.status,
      render: (tx) => <StatusBadge status={tx.status} />,
    },
    {
      key: "started_at",
      header: "Started",
      minWidth: 165,
      sortValue: (tx) => tx.started_at,
      render: (tx) => (
        <span className="font-mono text-[12px]" style={{ color: "var(--pt-text-muted)" }}>
          {formatTime(tx.started_at)}
        </span>
      ),
    },
  ];

  const auditCols: DataTableColumn<AuditEvent>[] = [
    {
      key: "seq",
      header: "Seq",
      minWidth: 72,
      sortValue: (ev) => ev.sequence_no ?? ev.id,
      render: (ev) => <span className="font-mono text-[12px]">#{ev.sequence_no ?? ev.id}</span>,
    },
    {
      key: "action",
      header: "Action",
      minWidth: 190,
      sortValue: (ev) => ev.action,
      render: (ev) => <span className="font-mono text-[12.5px] font-semibold">{ev.action}</span>,
    },
    {
      key: "resource",
      header: "Resource",
      minWidth: 210,
      sortValue: (ev) => `${ev.resource_type}:${ev.resource_id}`,
      render: (ev) => (
        <span className="font-mono text-[12px]" style={{ color: "var(--pt-text-secondary)" }}>
          {ev.resource_type}: {ev.resource_id}
        </span>
      ),
    },
    {
      key: "occurred_at",
      header: "Timestamp",
      align: "right",
      minWidth: 165,
      sortValue: (ev) => ev.occurred_at,
      render: (ev) => (
        <span className="font-mono text-[12px]" style={{ color: "var(--pt-text-muted)" }}>
          {formatTime(ev.occurred_at)}
        </span>
      ),
    },
  ];

  return (
    <div className="space-y-5">
      <PageHeader
        title="Enterprise Command Centre"
        subtitle="A quick 5-second check of the whole company — what's running fine, what's slow, and which customer orders got hit."
        actions={
          <>
            <Link to="/simulation-lab" className="pt-btn pt-btn-primary">
              Open Simulation Lab
            </Link>
            {healthQuery.data ? (
              <StatusBadge status={healthQuery.data.database_ready ? "OPERATIONAL" : "ERROR"} />
            ) : null}
          </>
        }
      />

      {error ? <ErrorBanner message={(error as Error).message} /> : null}

      {activeFaults.length > 0 ? (
        <div
          role="alert"
          className="flex flex-wrap items-center justify-between gap-3 rounded-md border px-4 py-2.5 text-[13.5px]"
          style={{
            backgroundColor: "var(--pt-err-bg)",
            borderColor: "var(--pt-err-border)",
            color: "var(--pt-err)",
          }}
        >
          <span className="flex items-center gap-2 font-semibold">
            <AlertTriangle size={16} aria-hidden="true" />
            <span>
              Active sandbox fault(s):{" "}
              {activeFaults.map((f) => `${f.target_service} (${f.fault_type})`).join(", ")}
            </span>
          </span>
          <Link to="/simulation-lab" className="inline-flex items-center gap-1 font-semibold underline">
            Manage Faults <ArrowRight size={14} />
          </Link>
        </div>
      ) : null}

      {/* 1. Enterprise Operational Health KPIs (4×2 spacious baseline grid) */}
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        <KpiCard
          label="Control Plane"
          value={healthQuery.data ? healthQuery.data.status.toUpperCase() : "—"}
          tone={healthQuery.data?.database_ready ? "ok" : "err"}
        />
        <KpiCard
          label="Active Faults"
          value={activeFaults.length}
          tone={activeFaults.length > 0 ? "err" : "ok"}
        />
        <KpiCard
          label="Open Incidents"
          value={openIncidents.length}
          tone={openIncidents.length > 0 ? "err" : "ok"}
        />
        <KpiCard
          label="Open Alerts"
          value={openAlerts.length}
          tone={openAlerts.length > 0 ? "warn" : "ok"}
        />
        <KpiCard
          label="Throughput (15m)"
          value={metrics ? `${metrics.throughput_rpm} rpm` : "—"}
        />
        <KpiCard
          label="Global p95"
          value={metrics ? `${metrics.p95_ms} ms` : "—"}
          tone={metrics && metrics.p95_ms > 450 ? "warn" : "neutral"}
        />
        <KpiCard
          label="Success Rate"
          value={metrics ? `${(metrics.success_rate * 100).toFixed(1)}%` : "—"}
          tone={metrics && metrics.success_rate < 0.98 ? "warn" : "ok"}
        />
        <KpiCard label="CMDB Items" value={orgQuery.data?.counts.config_items ?? "—"} />
      </div>

      {/* 2. Critical Incidents & 3. Business-Process Health */}
      <div className="grid gap-5 xl:grid-cols-12">
        <Panel
          className="xl:col-span-6"
          title="Active Incidents & Alerts"
          subtitle={`${openIncidents.length} open incidents · ${openAlerts.length} open alerts`}
          actions={
            <Link
              to="/incidents"
              className="inline-flex items-center gap-1 text-[13px] font-semibold hover:underline"
              style={{ color: "var(--pt-accent)" }}
            >
              Workspace <ArrowRight size={13} />
            </Link>
          }
        >
          {openIncidents.length === 0 ? (
            <EmptyState
              title="No active incidents"
              description="System is clear. Inject a fault or run anomaly detection in Simulation Lab."
            />
          ) : (
            <div className="space-y-2">
              {openIncidents.slice(0, 6).map((inc) => (
                <Link
                  key={inc.incident_key}
                  to={`/incidents?key=${encodeURIComponent(inc.incident_key)}`}
                  className="pt-subcard block px-3 py-2.5 transition-colors hover:border-sky-500"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <span className="font-mono text-[13.5px] font-bold">{inc.incident_key}</span>
                      <span
                        className="rounded px-1.5 py-0.5 font-mono text-[11px] font-semibold"
                        style={{
                          backgroundColor: "var(--pt-neutral-bg)",
                          color: "var(--pt-neutral)",
                        }}
                      >
                        {inc.priority}
                      </span>
                    </div>
                    <StatusBadge status={inc.status} />
                  </div>
                  <div className="mt-1 text-[13.5px] font-medium">{inc.title}</div>
                  <div
                    className="mt-0.5 font-mono text-[12px]"
                    style={{ color: "var(--pt-text-muted)" }}
                  >
                    service: {inc.affected_service} · severity: {inc.severity}
                  </div>
                </Link>
              ))}
            </div>
          )}
        </Panel>

        <Panel
          className="xl:col-span-6"
          title="Business-Process Health"
          subtitle="Live order, supply, accounting, and factory runs across all 4 workflows"
          actions={
            <Link
              to="/processes"
              className="inline-flex items-center gap-1 text-[13px] font-semibold hover:underline"
              style={{ color: "var(--pt-accent)" }}
            >
              Explorer <ArrowRight size={13} />
            </Link>
          }
        >
          <div className="grid gap-2.5 sm:grid-cols-2">
            {procs.map((p) => {
              const comp = p.transaction_counts.COMPLETED ?? 0;
              const fail =
                (p.transaction_counts.FAILED ?? 0) + (p.transaction_counts.COMPENSATED ?? 0);
              return (
                <Link
                  key={p.code}
                  to={`/processes`}
                  className="pt-subcard flex flex-col justify-between gap-2 p-3 transition-colors hover:border-sky-500"
                >
                  <div className="flex items-start justify-between gap-2">
                    <div className="text-[14px] font-semibold">{p.name}</div>
                    <StatusBadge status={fail > comp && comp > 0 ? "DEGRADED" : "LIVE"} />
                  </div>
                  <div
                    className="flex flex-wrap gap-x-3 gap-y-1 font-mono text-[12px] tabular-nums"
                    style={{ color: "var(--pt-text-muted)" }}
                  >
                    <span>OK: {comp}</span>
                    <span>Fail/Comp: {fail}</span>
                    <span>SLA: {p.sla_target_seconds}s</span>
                  </div>
                </Link>
              );
            })}
          </div>
        </Panel>
      </div>

      {/* 4. Service Health Matrix */}
      <Panel
        title="Service Health Matrix"
        subtitle="Speed and error rates for each app over the last 15 minutes (p95 = 95% of requests finished faster than this)"
        actions={
          <Link
            to="/observability"
            className="inline-flex items-center gap-1 text-[13px] font-semibold hover:underline"
            style={{ color: "var(--pt-accent)" }}
          >
            Observability <ArrowRight size={13} />
          </Link>
        }
      >
        <DataTable
          data={metrics?.services ?? []}
          columns={serviceCols}
          rowKey={(s) => s.service_name}
          searchPlaceholder="Filter services..."
          searchText={(s) => `${s.service_name} ${s.status}`}
          pageSize={10}
          defaultSortKey="p95_ms"
          defaultSortDir="desc"
          emptyTitle="No spans observed in the last 15 minutes"
          emptyDescription="Start background Order-to-Cash traffic from Simulation Lab to populate service health metrics."
          ariaLabel="Service Health Matrix"
        />
      </Panel>

      {/* 5. Recent Order-to-Cash Transactions */}
      <Panel
        title="Recent Order-to-Cash Transactions"
        subtitle="Customer orders traveling through every step: gateway → order → stock → payment → warehouse → finance"
        actions={
          <Link
            to="/processes"
            className="inline-flex items-center gap-1 text-[13px] font-semibold hover:underline"
            style={{ color: "var(--pt-accent)" }}
          >
            Open Explorer <ArrowRight size={13} />
          </Link>
        }
      >
        <DataTable
          data={txs}
          columns={txCols}
          rowKey={(tx) => tx.transaction_key}
          searchPlaceholder="Filter by order ID, customer, or stage..."
          searchText={(tx) =>
            `${tx.order_id ?? ""} ${tx.transaction_key} ${tx.customer_ref ?? ""} ${tx.status} ${tx.current_stage_code ?? ""}`
          }
          pageSize={10}
          emptyTitle="No Order-to-Cash transactions recorded yet"
          emptyDescription="Start a simulation run in Simulation Lab to generate distributed business transactions."
          ariaLabel="Recent Order-to-Cash Transactions"
        />
      </Panel>

      {/* 6. Integration, Job, and Change Summaries */}
      <div className="grid gap-4 lg:grid-cols-3">
        <Panel
          title="Integration Health"
          subtitle={`${intgs.length} messages passing between apps (DLQ = stuck waiting for retry)`}
          actions={
            <Link
              to="/integrations"
              className="text-[12.5px] font-semibold hover:underline"
              style={{ color: "var(--pt-accent)" }}
            >
              Details →
            </Link>
          }
        >
          {intgs.length === 0 ? (
            <EmptyState title="No integration events yet" />
          ) : (
            <div className="divide-y" style={{ borderColor: "var(--pt-border)" }}>
              {intgs.slice(0, 5).map((m) => (
                <div
                  key={m.message_id}
                  className="flex items-center justify-between gap-2 py-2 text-[13px]"
                >
                  <span className="truncate font-mono">{m.event_type}</span>
                  <StatusBadge status={m.status} />
                </div>
              ))}
            </div>
          )}
        </Panel>

        <Panel
          title="Scheduled Job Status"
          subtitle={`${jobs.length} recorded job executions`}
          actions={
            <Link
              to="/jobs"
              className="text-[12.5px] font-semibold hover:underline"
              style={{ color: "var(--pt-accent)" }}
            >
              History →
            </Link>
          }
        >
          {jobs.length === 0 ? (
            <EmptyState title="No job runs recorded yet" />
          ) : (
            <div className="divide-y" style={{ borderColor: "var(--pt-border)" }}>
              {jobs.slice(0, 5).map((j) => (
                <div
                  key={j.job_run_id}
                  className="flex items-center justify-between gap-2 py-2 text-[13px]"
                >
                  <span className="truncate font-mono">{j.job_code}</span>
                  <StatusBadge status={j.status} />
                </div>
              ))}
            </div>
          )}
        </Panel>

        <Panel
          title="Recent Deployments & Changes"
          subtitle={`${changes.length} tracked change requests`}
          actions={
            <Link
              to="/changes"
              className="text-[12.5px] font-semibold hover:underline"
              style={{ color: "var(--pt-accent)" }}
            >
              Changes →
            </Link>
          }
        >
          {changes.length === 0 ? (
            <EmptyState title="No change requests yet" />
          ) : (
            <div className="divide-y" style={{ borderColor: "var(--pt-border)" }}>
              {changes.slice(0, 5).map((c) => (
                <div
                  key={c.change_key}
                  className="flex items-center justify-between gap-2 py-2 text-[13px]"
                >
                  <span className="truncate font-mono">
                    {c.change_key} · {c.target_service}
                  </span>
                  <StatusBadge status={c.status} />
                </div>
              ))}
            </div>
          )}
        </Panel>
      </div>

      {/* 7. Recent Operational Activity (No nested vertical scroll) */}
      <Panel
        title="Recent Operational Activity"
        subtitle="Tamper-proof history of logins, faults, incidents, and admin actions"
        actions={
          <Link
            to="/audit"
            className="inline-flex items-center gap-1 text-[13px] font-semibold hover:underline"
            style={{ color: "var(--pt-accent)" }}
          >
            Audit Log <ArrowRight size={13} />
          </Link>
        }
      >
        <DataTable
          data={audits.slice(0, 20)}
          columns={auditCols}
          rowKey={(ev) => String(ev.id)}
          pageSize={10}
          emptyTitle={
            canReadAudit
              ? "No operational audit events yet"
              : "Restricted in Read-Only Guest mode (requires audit:read)"
          }
          ariaLabel="Recent Operational Activity"
        />
      </Panel>
    </div>
  );
}
