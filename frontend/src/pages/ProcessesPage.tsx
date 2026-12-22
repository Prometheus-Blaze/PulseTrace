import { useQuery } from "@tanstack/react-query";
import { ArrowRight, Search } from "lucide-react";
import { useState } from "react";
import { DataTable, type DataTableColumn } from "../components/DataTable";
import { EmptyState, ErrorBanner, PageHeader, Panel, StatusBadge, formatMoney, formatTime } from "../components/ui";
import { api, type ProcessTransaction } from "../lib/api";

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

  const txCols: DataTableColumn<ProcessTransaction>[] = [
    {
      key: "business_id",
      header: "Business ID",
      minWidth: 185,
      sortValue: (tx) =>
        tx.order_id ?? tx.purchase_order_id ?? tx.production_order_id ?? tx.period_key ?? tx.transaction_key,
      render: (tx) => (
        <span className="font-mono font-semibold">
          {tx.order_id ?? tx.purchase_order_id ?? tx.production_order_id ?? tx.period_key ?? tx.transaction_key}
        </span>
      ),
    },
    {
      key: "refs",
      header: "Linked References",
      minWidth: 230,
      render: (tx) => {
        const linked = [tx.payment_id, tx.invoice_id, tx.shipment_id, tx.integration_message_id]
          .filter(Boolean)
          .join(" · ");
        return (
          <span className="font-mono text-[12px]" style={{ color: "var(--pt-text-muted)" }}>
            {linked || "—"}
          </span>
        );
      },
    },
    {
      key: "amount",
      header: "Amount",
      align: "right",
      minWidth: 115,
      sortValue: (tx) => tx.amount_cents,
      render: (tx) => (
        <span className="font-mono tabular-nums">{formatMoney(tx.amount_cents, tx.currency)}</span>
      ),
    },
    {
      key: "status",
      header: "Status",
      minWidth: 135,
      sortValue: (tx) => tx.status,
      render: (tx) => <StatusBadge status={tx.status} />,
    },
    {
      key: "trace_id",
      header: "Trace ID",
      minWidth: 140,
      render: (tx) => (
        <span className="font-mono text-[12px]" style={{ color: "var(--pt-text-muted)" }}>
          {tx.trace_id ? `${tx.trace_id.slice(0, 14)}…` : "—"}
        </span>
      ),
    },
  ];

  return (
    <div className="space-y-5">
      <PageHeader
        title="Business Process Explorer"
        subtitle="Trace end-to-end synthetic transactions across participating services by order, invoice, payment, shipment, PO, or trace ID."
      />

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
              className="pt-btn pt-btn-sm"
              style={{
                borderColor: active ? "var(--pt-accent)" : "var(--pt-border)",
                backgroundColor: active ? "var(--pt-accent-soft)" : "var(--pt-surface)",
                color: active ? "var(--pt-accent)" : "var(--pt-text)",
              }}
            >
              <span>{proc.name}</span>
              <span className="font-mono text-[11px] opacity-80">
                {proc.is_live ? "LIVE" : "Planned"}
              </span>
            </button>
          );
        })}
      </div>

      {activeProcess ? (
        <Panel
          title={`${activeProcess.name} (${activeProcess.template_type})`}
          subtitle={activeProcess.description}
        >
          <div className="flex flex-wrap items-center gap-2">
            {activeProcess.stages.map((stage, idx) => (
              <div key={stage.stage_code} className="flex items-center gap-2">
                <div className="pt-subcard px-3 py-2 text-[13px]">
                  <div className="font-semibold">
                    {stage.stage_order}. {stage.name}
                  </div>
                  <div className="font-mono text-[11.5px]" style={{ color: "var(--pt-text-muted)" }}>
                    {stage.responsible_ci_key ?? "unassigned (planned)"}
                  </div>
                </div>
                {idx < activeProcess.stages.length - 1 ? (
                  <ArrowRight size={14} style={{ color: "var(--pt-text-muted)" }} aria-hidden="true" />
                ) : null}
              </div>
            ))}
          </div>
        </Panel>
      ) : null}

      <Panel
        title="Business Transactions"
        subtitle={
          activeSearch ? `Search results for "${activeSearch}"` : `Latest records for ${selectedProcess}`
        }
        actions={
          <form
            className="flex flex-wrap items-center gap-2"
            onSubmit={(e) => {
              e.preventDefault();
              setActiveSearch(searchTerm.trim());
            }}
          >
            <div className="relative">
              <Search
                size={14}
                className="pointer-events-none absolute top-1/2 left-2.5 -translate-y-1/2"
                style={{ color: "var(--pt-text-muted)" }}
                aria-hidden="true"
              />
              <input
                value={searchTerm}
                onChange={(e) => setSearchTerm(e.target.value)}
                placeholder="ORD-, PO-, PRD-, INV-, 2026-..."
                aria-label="Search transactions globally"
                className="pt-input w-64 pl-8 font-mono"
              />
            </div>
            <button type="submit" className="pt-btn pt-btn-primary pt-btn-sm">
              Search
            </button>
            {activeSearch ? (
              <button
                type="button"
                onClick={() => {
                  setSearchTerm("");
                  setActiveSearch("");
                }}
                className="pt-btn pt-btn-secondary pt-btn-sm"
              >
                Clear
              </button>
            ) : null}
          </form>
        }
      >
        <DataTable
          data={txQuery.data ?? []}
          columns={txCols}
          rowKey={(tx) => tx.transaction_key}
          onRowClick={(tx) => setSelectedTxKey(tx.transaction_key)}
          selectedRowKey={selectedTxKey}
          loading={txQuery.isLoading}
          pageSize={15}
          emptyTitle="No matching transactions found"
          ariaLabel="Business process transactions"
        />
      </Panel>

      {detailQuery.data ? (
        <div className="grid gap-4 lg:grid-cols-2">
          <Panel
            title={`Stage Timeline — ${detailQuery.data.order_id ?? detailQuery.data.transaction_key}`}
            subtitle={`Status: ${detailQuery.data.status}${detailQuery.data.failure_reason ? ` · ${detailQuery.data.failure_reason}` : ""}`}
          >
            <ol className="space-y-2 text-[13px]">
              {detailQuery.data.events.map((ev) => (
                <li key={ev.id} className="pt-subcard px-3 py-2.5">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="font-mono font-semibold">{ev.stage_code}</span>
                    <div className="flex items-center gap-2">
                      {ev.duration_ms !== null ? (
                        <span
                          className="font-mono text-[12px] tabular-nums"
                          style={{ color: "var(--pt-text-muted)" }}
                        >
                          {ev.duration_ms.toFixed(1)} ms
                        </span>
                      ) : null}
                      <StatusBadge status={ev.status} />
                    </div>
                  </div>
                  <div className="mt-1 text-[12.5px]" style={{ color: "var(--pt-text-muted)" }}>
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
              <EmptyState title="No spans ingested for this trace yet" />
            ) : (
              <div className="space-y-1.5">
                {(spansQuery.data ?? []).map((sp) => (
                  <div
                    key={`${sp.span_id}-${sp.operation_name}`}
                    className="pt-subcard flex flex-wrap items-center justify-between gap-2 px-3 py-2 font-mono text-[12px]"
                  >
                    <div className="min-w-0 truncate">
                      <strong>{sp.service_name}</strong> · {sp.operation_name}
                    </div>
                    <div className="flex shrink-0 items-center gap-2">
                      <span className="tabular-nums">{sp.duration_ms.toFixed(2)} ms</span>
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
