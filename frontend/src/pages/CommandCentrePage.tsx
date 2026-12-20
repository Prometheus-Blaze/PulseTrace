import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { ErrorBanner, Panel, StatusBadge, formatMoney, formatTime } from "../components/ui";
import { api } from "../lib/api";

export function CommandCentrePage() {
  const healthQuery = useQuery({ queryKey: ["health"], queryFn: api.health, refetchInterval: 15000 });
  const orgQuery = useQuery({ queryKey: ["org"], queryFn: api.organization, refetchInterval: 15000 });
  const txQuery = useQuery({
    queryKey: ["o2c-tx"],
    queryFn: () => api.processTransactions("ORDER_TO_CASH"),
    refetchInterval: 15000,
  });

  const error = healthQuery.error || orgQuery.error;
  const counts = orgQuery.data?.counts ?? {};
  const txs = txQuery.data ?? [];

  const kpis = [
    { label: "Control Plane", value: healthQuery.data ? healthQuery.data.status.toUpperCase() : "—" },
    { label: "CMDB Items", value: counts.config_items ?? "—" },
    { label: "CMDB Dependencies", value: counts.relationships ?? "—" },
    { label: "Live Processes", value: counts.business_processes ?? "—" },
    { label: "Tx Completed", value: counts.transactions_completed ?? "—" },
    { label: "Tx Failed / Comp.", value: counts.transactions_failed ?? "—" },
    { label: "Async Messages", value: counts.integration_messages ?? "—" },
    { label: "Scheduled Jobs", value: counts.scheduled_job_runs ?? "—" },
  ];

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <div>
          <h1 className="text-lg font-semibold tracking-tight">Enterprise Command Centre</h1>
          <p className="text-xs" style={{ color: "var(--pt-text-muted)" }}>
            Live Phase 1b telemetry across all 4 Northstar workflows backed strictly by PulseTrace API records.
          </p>
        </div>
        {healthQuery.data ? (
          <div className="flex items-center gap-2 text-xs">
            <span style={{ color: "var(--pt-text-muted)" }}>
              Telemetry mode: <strong className="font-mono">{healthQuery.data.telemetry_mode}</strong>
            </span>
            <StatusBadge status={healthQuery.data.database_ready ? "OPERATIONAL" : "ERROR"} />
          </div>
        ) : null}
      </div>

      {error ? <ErrorBanner message={(error as Error).message} /> : null}

      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        {kpis.map((item) => (
          <div
            key={item.label}
            className="rounded-md border px-3.5 py-3"
            style={{ backgroundColor: "var(--pt-surface)", borderColor: "var(--pt-border)" }}
          >
            <div className="text-[11px] font-medium uppercase tracking-wide" style={{ color: "var(--pt-text-muted)" }}>
              {item.label}
            </div>
            <div className="mt-1 font-mono text-xl font-semibold">{item.value}</div>
          </div>
        ))}
      </div>

      <div className="grid gap-4 lg:grid-cols-3">
        <div className="lg:col-span-2">
          <Panel
            title="Recent Order-to-Cash Transactions"
            subtitle="Live distributed transactions across api_gateway → order → inventory → payment → warehouse → finance"
            actions={
              <Link to="/processes" className="text-xs font-medium" style={{ color: "var(--pt-accent)" }}>
                Open Explorer →
              </Link>
            }
          >
            {txs.length === 0 ? (
              <div className="py-6 text-center text-xs" style={{ color: "var(--pt-text-muted)" }}>
                No transactions recorded yet. Run{" "}
                <code className="rounded bg-slate-500/15 px-1.5 py-0.5">
                  python scripts/run_local_slice.py --generate-orders 5
                </code>{" "}
                to execute live Order-to-Cash traffic.
              </div>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead>
                    <tr className="border-b" style={{ borderColor: "var(--pt-border)", color: "var(--pt-text-muted)" }}>
                      <th className="py-2 pr-3 font-medium">Order ID</th>
                      <th className="py-2 pr-3 font-medium">Customer</th>
                      <th className="py-2 pr-3 font-medium">Amount</th>
                      <th className="py-2 pr-3 font-medium">Stage</th>
                      <th className="py-2 pr-3 font-medium">Status</th>
                      <th className="py-2 font-medium">Started</th>
                    </tr>
                  </thead>
                  <tbody>
                    {txs.slice(0, 10).map((tx) => (
                      <tr key={tx.transaction_key} className="border-b last:border-b-0" style={{ borderColor: "var(--pt-border)" }}>
                        <td className="py-2 pr-3 font-mono font-medium">{tx.order_id ?? tx.transaction_key}</td>
                        <td className="py-2 pr-3">{tx.customer_ref ?? "—"}</td>
                        <td className="py-2 pr-3 font-mono">{formatMoney(tx.amount_cents, tx.currency)}</td>
                        <td className="py-2 pr-3 font-mono text-[11px]">{tx.current_stage_code ?? "—"}</td>
                        <td className="py-2 pr-3">
                          <StatusBadge status={tx.status} />
                        </td>
                        <td className="py-2 text-[11px]" style={{ color: "var(--pt-text-muted)" }}>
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

        <Panel title="Business Units" subtitle="Seeded Northstar Industrial Group structure">
          <div className="space-y-2.5">
            {(orgQuery.data?.business_units ?? []).map((bu) => (
              <div
                key={bu.code}
                className="rounded border px-3 py-2"
                style={{ backgroundColor: "var(--pt-surface-muted)", borderColor: "var(--pt-border)" }}
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="text-xs font-semibold">{bu.name}</span>
                  <span className="font-mono text-[10px]" style={{ color: "var(--pt-text-muted)" }}>
                    {bu.region}
                  </span>
                </div>
                <div className="mt-0.5 text-[11px]" style={{ color: "var(--pt-text-muted)" }}>
                  {bu.description}
                </div>
              </div>
            ))}
          </div>
        </Panel>
      </div>
    </div>
  );
}
