import { useQuery } from "@tanstack/react-query";
import { AlertTriangle } from "lucide-react";
import { Link } from "react-router-dom";
import { ErrorBanner, Panel, StatusBadge, formatMoney, formatTime } from "../components/ui";
import { api } from "../lib/api";

export function CommandCentrePage() {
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
  const auditQuery = useQuery({ queryKey: ["cc-audit"], queryFn: api.auditEvents, refetchInterval: 10000 });

  const error = healthQuery.error || orgQuery.error;
  const metrics = metricsQuery.data;
  const activeFaults = faultsQuery.data ?? [];
  const openIncidents = (incidentsQuery.data ?? []).filter((i) => !["Resolved", "Closed"].includes(i.status));
  const openAlerts = (alertsQuery.data ?? []).filter((a) => a.status !== "resolved");
  const procs = processesQuery.data ?? [];
  const txs = txQuery.data ?? [];
  const intgs = intgQuery.data ?? [];
  const jobs = jobsQuery.data ?? [];
  const changes = changesQuery.data ?? [];
  const audits = auditQuery.data ?? [];

  const kpis = [
    { label: "Control Plane", value: healthQuery.data ? healthQuery.data.status.toUpperCase() : "—" },
    { label: "Active Faults", value: activeFaults.length },
    { label: "Open Incidents", value: openIncidents.length },
    { label: "Open Alerts", value: openAlerts.length },
    { label: "Throughput (15m)", value: metrics ? `${metrics.throughput_rpm} rpm` : "—" },
    { label: "Global p95", value: metrics ? `${metrics.p95_ms} ms` : "—" },
    { label: "Success Rate", value: metrics ? `${(metrics.success_rate * 100).toFixed(1)}%` : "—" },
    { label: "CMDB Items", value: orgQuery.data?.counts.config_items ?? "—" },
  ];

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <div>
          <h1 className="text-3xl font-bold font-semibold tracking-tight">Enterprise Command Centre</h1>
          <p className="mt-0.5 text-base" style={{ color: "var(--pt-text-muted)" }}>
            Unified operational health across Northstar services, business processes, active incidents, and live telemetry.
          </p>
        </div>
        <div className="flex items-center gap-2 text-sm">
          <Link
            to="/simulation-lab"
            className="rounded bg-sky-600 px-2.5 py-1 font-medium text-white hover:bg-sky-700"
          >
            Open Simulation Lab
          </Link>
          {healthQuery.data ? (
            <StatusBadge status={healthQuery.data.database_ready ? "OPERATIONAL" : "ERROR"} />
          ) : null}
        </div>
      </div>

      {error ? <ErrorBanner message={(error as Error).message} /> : null}

      {activeFaults.length > 0 ? (
        <div
          className="flex flex-wrap items-center justify-between gap-2 rounded-md border px-4 py-2 text-sm"
          style={{
            backgroundColor: "var(--pt-err-bg)",
            borderColor: "var(--pt-err)",
            color: "var(--pt-err)",
          }}
        >
          <span className="flex items-center gap-2 font-medium">
            <AlertTriangle size={14} />
            Active sandbox fault(s): {activeFaults.map((f) => `${f.target_service} (${f.fault_type})`).join(", ")}
          </span>
          <Link to="/simulation-lab" className="font-semibold underline">
            Manage Faults →
          </Link>
        </div>
      ) : null}

      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        {kpis.map((item) => (
          <div
            key={item.label}
            className="rounded-md border px-4 py-3"
            style={{ backgroundColor: "var(--pt-surface)", borderColor: "var(--pt-border)" }}
          >
            <div className="text-sm font-medium uppercase tracking-wide" style={{ color: "var(--pt-text-muted)" }}>
              {item.label}
            </div>
            <div className="mt-1 whitespace-nowrap font-mono text-xl font-semibold">{item.value}</div>
          </div>
        ))}
      </div>

      <div className="grid gap-5 lg:grid-cols-2">
        <Panel
          title="B. Business-Process Health"
          subtitle="Live execution totals across all 4 Northstar templates"
          actions={
            <Link to="/processes" className="text-sm font-medium" style={{ color: "var(--pt-accent)" }}>
              Explorer →
            </Link>
          }
        >
          <div className="space-y-2.5 text-sm">
            {procs.map((p) => {
              const comp = p.transaction_counts.COMPLETED ?? 0;
              const fail = (p.transaction_counts.FAILED ?? 0) + (p.transaction_counts.COMPENSATED ?? 0);
              return (
                <div
                  key={p.code}
                  className="flex items-center justify-between gap-2 rounded border px-3 py-2"
                  style={{ backgroundColor: "var(--pt-bg)", borderColor: "var(--pt-border)" }}
                >
                  <div>
                    <div className="font-medium">{p.name}</div>
                    <div className="font-mono text-xs" style={{ color: "var(--pt-text-muted)" }}>
                      OK {comp} · Fail/Comp {fail} · SLA {p.sla_target_seconds}s
                    </div>
                  </div>
                  <StatusBadge status={fail > comp && comp > 0 ? "DEGRADED" : "LIVE"} />
                </div>
              );
            })}
          </div>
        </Panel>

        <Panel
          title="C. Active Incidents & Alerts"
          subtitle={`${openIncidents.length} open incidents · ${openAlerts.length} open alerts`}
          actions={
            <Link to="/incidents" className="text-sm font-medium" style={{ color: "var(--pt-accent)" }}>
              Workspace →
            </Link>
          }
        >
          {openIncidents.length === 0 ? (
            <div className="py-6 text-center text-sm" style={{ color: "var(--pt-text-muted)" }}>
              No active incidents. Inject a fault or run detection in Simulation Lab.
            </div>
          ) : (
            <div className="space-y-2 text-sm">
              {openIncidents.slice(0, 5).map((inc) => (
                <Link
                  key={inc.incident_key}
                  to={`/incidents?key=${encodeURIComponent(inc.incident_key)}`}
                  className="block rounded border p-2.5 hover:bg-sky-500/5"
                  style={{ backgroundColor: "var(--pt-bg)", borderColor: "var(--pt-border)" }}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-mono font-semibold">{inc.incident_key}</span>
                    <StatusBadge status={inc.status} />
                  </div>
                  <div className="mt-0.5 line-clamp-1 font-medium">{inc.title}</div>
                  <div className="font-mono text-xs" style={{ color: "var(--pt-text-muted)" }}>
                    {inc.affected_service} · {inc.priority}
                  </div>
                </Link>
              ))}
            </div>
          )}
        </Panel>
      </div>

      <Panel
        title="D. Service Health Matrix"
        subtitle="Observed 15m span latency & error rate"
        actions={
          <Link to="/observability" className="text-sm font-medium" style={{ color: "var(--pt-accent)" }}>
            Metrics →
          </Link>
        }
      >
        {(metrics?.services ?? []).length === 0 ? (
          <div className="py-6 text-center text-sm" style={{ color: "var(--pt-text-muted)" }}>
            No spans in last 15m. Start traffic in Simulation Lab.
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead>
                <tr className="border-b" style={{ borderColor: "var(--pt-border)", color: "var(--pt-text-muted)" }}>
                  <th className="py-2 pr-4">Service</th>
                  <th className="py-2 pr-4">Spans</th>
                  <th className="py-2 pr-4">Throughput</th>
                  <th className="py-2 pr-4">p50</th>
                  <th className="py-2 pr-4">p95</th>
                  <th className="py-2 pr-4">Error Rate</th>
                  <th className="py-2">State</th>
                </tr>
              </thead>
              <tbody>
                {(metrics?.services ?? []).map((s) => (
                  <tr key={s.service_name} className="border-b last:border-b-0" style={{ borderColor: "var(--pt-border)" }}>
                    <td className="py-2 pr-4 font-mono font-medium">{s.service_name}</td>
                    <td className="py-2 pr-4 font-mono">{s.span_count}</td>
                    <td className="py-2 pr-4 font-mono">{s.throughput_rpm} rpm</td>
                    <td className="py-2 pr-4 font-mono">{s.p50_ms} ms</td>
                    <td className="py-2 pr-4 font-mono">{s.p95_ms} ms</td>
                    <td className="py-2 pr-4 font-mono">{(s.error_rate * 100).toFixed(1)}%</td>
                    <td className="py-2">
                      <StatusBadge status={s.status} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Panel>

      <div className="space-y-5">
        <div>
          <Panel
            title="F. Recent Order-to-Cash Transactions"
            subtitle="Live distributed transactions across api-gateway → order → inventory → payment → warehouse → finance"
            actions={
              <Link to="/processes" className="text-sm font-medium" style={{ color: "var(--pt-accent)" }}>
                Open Explorer →
              </Link>
            }
          >
            {txs.length === 0 ? (
              <div className="py-6 text-center text-sm" style={{ color: "var(--pt-text-muted)" }}>
                No transactions recorded yet. Start a simulation run in Simulation Lab.
              </div>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-sm">
                  <thead>
                    <tr className="border-b" style={{ borderColor: "var(--pt-border)", color: "var(--pt-text-muted)" }}>
                      <th className="py-1.5 pr-3">Order ID</th>
                      <th className="py-1.5 pr-3">Customer</th>
                      <th className="py-1.5 pr-3">Amount</th>
                      <th className="py-1.5 pr-3">Stage</th>
                      <th className="py-1.5 pr-3">Status</th>
                      <th className="py-1.5">Started</th>
                    </tr>
                  </thead>
                  <tbody>
                    {txs.slice(0, 8).map((tx) => (
                      <tr key={tx.transaction_key} className="border-b last:border-b-0" style={{ borderColor: "var(--pt-border)" }}>
                        <td className="py-1.5 pr-3 font-mono font-medium">
                          <Link to={`/processes?q=${encodeURIComponent(tx.order_id ?? tx.transaction_key)}`} className="hover:underline">
                            {tx.order_id ?? tx.transaction_key}
                          </Link>
                        </td>
                        <td className="py-1.5 pr-3">{tx.customer_ref ?? "—"}</td>
                        <td className="py-1.5 pr-3 font-mono">{formatMoney(tx.amount_cents, tx.currency)}</td>
                        <td className="py-1.5 pr-3 font-mono">{tx.current_stage_code ?? "—"}</td>
                        <td className="py-1.5 pr-3">
                          <StatusBadge status={tx.status} />
                        </td>
                        <td className="py-1.5 text-xs" style={{ color: "var(--pt-text-muted)" }}>
                          {formatTime(tx.started_at)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Panel>
        </div>

        <div>
          <Panel
            title="E. Recent Operational Activity"
            subtitle="Append-only control-plane audit events"
            actions={
              <Link to="/audit" className="text-sm font-medium" style={{ color: "var(--pt-accent)" }}>
                Audit Log →
              </Link>
            }
          >
            <div className="max-h-72 space-y-2 overflow-y-auto text-sm">
              {audits.slice(0, 8).map((ev) => (
                <div key={ev.id} className="border-b pb-1.5 last:border-b-0" style={{ borderColor: "var(--pt-border)" }}>
                  <div className="flex flex-wrap justify-between gap-2 font-mono text-xs" style={{ color: "var(--pt-text-muted)" }}>
                    <span>{ev.action}</span>
                    <span>{formatTime(ev.occurred_at)}</span>
                  </div>
                  <div className="truncate font-mono text-xs">
                    {ev.resource_type}: {ev.resource_id}
                  </div>
                </div>
              ))}
            </div>
          </Panel>
        </div>
      </div>

      <div className="grid gap-4 lg:grid-cols-3">
        <Panel
          title="G. Integration Health"
          subtitle={`${intgs.length} tracked async outbox/DLQ events`}
          actions={
            <Link to="/integrations" className="text-sm font-medium" style={{ color: "var(--pt-accent)" }}>
              Details →
            </Link>
          }
        >
          <div className="space-y-2 text-sm">
            {intgs.slice(0, 4).map((m) => (
              <div key={m.message_id} className="flex items-center justify-between border-b pb-1.5 last:border-b-0" style={{ borderColor: "var(--pt-border)" }}>
                <span className="truncate font-mono">{m.event_type}</span>
                <StatusBadge status={m.status} />
              </div>
            ))}
          </div>
        </Panel>

        <Panel
          title="H. Scheduled Job Status"
          subtitle={`${jobs.length} recorded job executions`}
          actions={
            <Link to="/jobs" className="text-sm font-medium" style={{ color: "var(--pt-accent)" }}>
              History →
            </Link>
          }
        >
          <div className="space-y-2 text-sm">
            {jobs.slice(0, 4).map((j) => (
              <div key={j.job_run_id} className="flex items-center justify-between border-b pb-1.5 last:border-b-0" style={{ borderColor: "var(--pt-border)" }}>
                <span className="truncate font-mono">{j.job_code}</span>
                <StatusBadge status={j.status} />
              </div>
            ))}
          </div>
        </Panel>

        <Panel
          title="I. Recent Deployments & Changes"
          subtitle={`${changes.length} tracked change requests`}
          actions={
            <Link to="/changes" className="text-sm font-medium" style={{ color: "var(--pt-accent)" }}>
              Changes →
            </Link>
          }
        >
          <div className="space-y-2 text-sm">
            {changes.slice(0, 4).map((c) => (
              <div
                key={c.change_key}
                className="flex items-center justify-between gap-2 border-b pb-1.5 last:border-b-0"
                style={{ borderColor: "var(--pt-border)" }}
              >
                <span className="truncate font-mono">
                  {c.change_key} · {c.target_service}
                </span>
                <StatusBadge status={c.status} />
              </div>
            ))}
          </div>
        </Panel>
      </div>
    </div>
  );
}
