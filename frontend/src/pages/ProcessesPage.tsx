import { useQuery } from "@tanstack/react-query";
import { Search } from "lucide-react";
import { useState } from "react";
import { ErrorBanner, Panel, StatusBadge, formatMoney, formatTime } from "../components/ui";
import { api } from "../lib/api";

export function ProcessesPage() {
  const [selectedProcess, setSelectedProcess] = useState("ORDER_TO_CASH");
  const [searchTerm, setSearchTerm] = useState("");
  const [activeSearch, setActiveSearch] = useState("");
  const [selectedTxKey, setSelectedTxKey] = useState<string | null>(null);

  const procsQuery = useQuery({ queryKey: ["processes"], queryFn: api.processes });
  const txQuery = useQuery({
    queryKey: ["proc-tx", selectedProcess, activeSearch],
    queryFn: () =>
      activeSearch ? api.searchTransactions(activeSearch) : api.processTransactions(selectedProcess),
  });
  const detailQuery = useQuery({
    queryKey: ["tx-detail", selectedTxKey],
    queryFn: () => api.transactionDetail(selectedTxKey!),
    enabled: Boolean(selectedTxKey),
  });
  const traceId = detailQuery.data?.trace_id ?? null;
  const spansQuery = useQuery({
    queryKey: ["trace-spans", traceId],
    queryFn: () => api.traceSpans(traceId!),
    enabled: Boolean(traceId),
  });

  const activeProcess = (procsQuery.data ?? []).find((p) => p.code === selectedProcess);

  return (
    <div className="space-y-5">
      <div>
        <h1 className="text-lg font-semibold tracking-tight">Business Process Explorer</h1>
        <p className="text-xs" style={{ color: "var(--pt-text-muted)" }}>
          Trace end-to-end synthetic transactions across participating services by order, invoice, payment, shipment, PO, or trace ID.
        </p>
      </div>

      {procsQuery.error ? <ErrorBanner message={(procsQuery.error as Error).message} /> : null}

      <div className="flex flex-wrap gap-2">
        {(procsQuery.data ?? []).map((proc) => {
          const active = proc.code === selectedProcess;
          return (
            <button
              key={proc.code}
              type="button"
              onClick={() => {
                setSelectedProcess(proc.code);
                setActiveSearch("");
                setSelectedTxKey(null);
              }}
              className="cursor-pointer rounded border px-3 py-1.5 text-xs font-medium"
              style={{
                borderColor: active ? "var(--pt-accent)" : "var(--pt-border)",
                backgroundColor: active ? "var(--pt-accent-soft)" : "var(--pt-surface)",
                color: active ? "var(--pt-accent)" : "var(--pt-text)",
              }}
            >
              {proc.name}{" "}
              <span className="ml-1 font-mono text-[10px] opacity-75">
                {proc.is_live ? "LIVE" : "Planned"}
              </span>
            </button>
          );
        })}
      </div>

      {activeProcess ? (
        <Panel title={`${activeProcess.name} (${activeProcess.template_type})`} subtitle={activeProcess.description}>
          <div className="flex flex-wrap items-center gap-2">
            {activeProcess.stages.map((stage, idx) => (
              <div key={stage.stage_code} className="flex items-center gap-2">
                <div
                  className="rounded border px-2.5 py-1.5 text-xs"
                  style={{ backgroundColor: "var(--pt-surface-muted)", borderColor: "var(--pt-border)" }}
                >
                  <div className="font-semibold">
                    {stage.stage_order}. {stage.name}
                  </div>
                  <div className="font-mono text-[10px]" style={{ color: "var(--pt-text-muted)" }}>
                    {stage.responsible_ci_key ?? "unassigned (planned)"}
                  </div>
                </div>
                {idx < activeProcess.stages.length - 1 ? (
                  <span className="text-xs" style={{ color: "var(--pt-text-muted)" }}>
                    →
                  </span>
                ) : null}
              </div>
            ))}
          </div>
        </Panel>
      ) : null}

      <Panel
        title="Transactions"
        subtitle={activeSearch ? `Search results for "${activeSearch}"` : `Latest records for ${selectedProcess}`}
        actions={
          <form
            className="flex items-center gap-2"
            onSubmit={(e) => {
              e.preventDefault();
              setActiveSearch(searchTerm.trim());
            }}
          >
            <div className="relative">
              <Search size={13} className="pointer-events-none absolute top-2 left-2.5 opacity-60" />
              <input
                value={searchTerm}
                onChange={(e) => setSearchTerm(e.target.value)}
                placeholder="ORD-, PO-, PRD-, INV-, 2026-..."
                className="w-60 rounded border py-1 pr-2.5 pl-8 font-mono text-xs outline-none"
                style={{
                  backgroundColor: "var(--pt-surface-muted)",
                  borderColor: "var(--pt-border)",
                  color: "var(--pt-text)",
                }}
              />
            </div>
            <button
              type="submit"
              className="cursor-pointer rounded border px-2.5 py-1 text-xs font-medium"
              style={{ borderColor: "var(--pt-border)", backgroundColor: "var(--pt-accent-soft)", color: "var(--pt-accent)" }}
            >
              Search
            </button>
          </form>
        }
      >
        {(txQuery.data ?? []).length === 0 ? (
          <div className="py-5 text-center text-xs" style={{ color: "var(--pt-text-muted)" }}>
            No matching transactions found.
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b" style={{ borderColor: "var(--pt-border)", color: "var(--pt-text-muted)" }}>
                  <th className="py-2 pr-3 font-medium">Business ID</th>
                  <th className="py-2 pr-3 font-medium">Linked Refs</th>
                  <th className="py-2 pr-3 font-medium">Amount</th>
                  <th className="py-2 pr-3 font-medium">Status</th>
                  <th className="py-2 font-medium">Trace ID</th>
                </tr>
              </thead>
              <tbody>
                {(txQuery.data ?? []).map((tx) => {
                  const primaryId =
                    tx.order_id ??
                    tx.purchase_order_id ??
                    tx.production_order_id ??
                    tx.period_key ??
                    tx.transaction_key;
                  const linkedRefs = [
                    tx.payment_id,
                    tx.invoice_id,
                    tx.shipment_id,
                    tx.integration_message_id,
                  ]
                    .filter(Boolean)
                    .join(" · ");
                  return (
                    <tr
                      key={tx.transaction_key}
                      onClick={() => setSelectedTxKey(tx.transaction_key)}
                      className="cursor-pointer border-b last:border-b-0"
                      style={{
                        borderColor: "var(--pt-border)",
                        backgroundColor:
                          selectedTxKey === tx.transaction_key ? "var(--pt-accent-soft)" : "transparent",
                      }}
                    >
                      <td className="py-2 pr-3 font-mono font-medium">{primaryId}</td>
                      <td className="py-2 pr-3 font-mono text-[11px]" style={{ color: "var(--pt-text-muted)" }}>
                        {linkedRefs || "—"}
                      </td>
                      <td className="py-2 pr-3 font-mono">{formatMoney(tx.amount_cents, tx.currency)}</td>
                      <td className="py-2 pr-3">
                        <StatusBadge status={tx.status} />
                      </td>
                      <td className="py-2 font-mono text-[11px]" style={{ color: "var(--pt-text-muted)" }}>
                        {tx.trace_id ? `${tx.trace_id.slice(0, 12)}…` : "—"}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </Panel>

      {detailQuery.data ? (
        <div className="grid gap-4 lg:grid-cols-2">
          <Panel
            title={`Stage Timeline — ${detailQuery.data.order_id ?? detailQuery.data.transaction_key}`}
            subtitle={`Status: ${detailQuery.data.status}${detailQuery.data.failure_reason ? ` · ${detailQuery.data.failure_reason}` : ""}`}
          >
            <ol className="space-y-2 text-xs">
              {detailQuery.data.events.map((ev) => (
                <li
                  key={ev.id}
                  className="rounded border px-3 py-2"
                  style={{ backgroundColor: "var(--pt-surface-muted)", borderColor: "var(--pt-border)" }}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-mono font-semibold">{ev.stage_code}</span>
                    <div className="flex items-center gap-2">
                      {ev.duration_ms !== null ? (
                        <span className="font-mono text-[10px]" style={{ color: "var(--pt-text-muted)" }}>
                          {ev.duration_ms.toFixed(1)} ms
                        </span>
                      ) : null}
                      <StatusBadge status={ev.status} />
                    </div>
                  </div>
                  <div className="mt-1" style={{ color: "var(--pt-text-muted)" }}>
                    {ev.message} ({ev.ci_key ?? "n/a"}) · {formatTime(ev.occurred_at)}
                  </div>
                </li>
              ))}
            </ol>
          </Panel>

          <Panel
            title="Correlated OpenTelemetry Spans"
            subtitle={traceId ? `trace_id: ${traceId}` : "No trace_id attached"}
          >
            {(spansQuery.data ?? []).length === 0 ? (
              <div className="py-4 text-xs" style={{ color: "var(--pt-text-muted)" }}>
                No spans ingested for this trace yet.
              </div>
            ) : (
              <div className="space-y-1.5 text-xs">
                {(spansQuery.data ?? []).map((sp) => (
                  <div
                    key={`${sp.span_id}-${sp.operation_name}`}
                    className="flex items-center justify-between gap-2 rounded border px-2.5 py-1.5 font-mono text-[11px]"
                    style={{ backgroundColor: "var(--pt-surface-muted)", borderColor: "var(--pt-border)" }}
                  >
                    <div className="min-w-0 truncate">
                      <strong>{sp.service_name}</strong> · {sp.operation_name}
                    </div>
                    <div className="flex shrink-0 items-center gap-2">
                      <span>{sp.duration_ms.toFixed(2)}ms</span>
                      <StatusBadge status={sp.status_code} />
                    </div>
                  </div>
                ))}
              </div>
            )}
          </Panel>
        </div>
      ) : null}
    </div>
  );
}
