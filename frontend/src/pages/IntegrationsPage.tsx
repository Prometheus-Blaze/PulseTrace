import { useQuery } from "@tanstack/react-query";
import { DataTable, type DataTableColumn } from "../components/DataTable";
import { PageHeader, Panel, StatusBadge, formatTime } from "../components/ui";
import { api, type IntegrationMessageItem } from "../lib/api";

export function IntegrationsPage() {
  const msgsQuery = useQuery({
    queryKey: ["integration-messages"],
    queryFn: api.integrationMessages,
    refetchInterval: 10000,
  });

  const rows = msgsQuery.data ?? [];
  const dlqCount = rows.filter((m) => m.status === "DEAD_LETTERED").length;

  const cols: DataTableColumn<IntegrationMessageItem>[] = [
    {
      key: "message_id",
      header: "Message ID",
      minWidth: 165,
      sortValue: (m) => m.message_id,
      render: (m) => <span className="font-mono font-semibold">{m.message_id}</span>,
    },
    {
      key: "event_type",
      header: "Event Type",
      minWidth: 195,
      sortValue: (m) => m.event_type,
      render: (m) => <span className="font-mono">{m.event_type}</span>,
    },
    {
      key: "route",
      header: "Route",
      minWidth: 225,
      render: (m) => (
        <span className="font-mono text-[12px]" style={{ color: "var(--pt-text-secondary)" }}>
          {m.source_service} → {m.target_service}
        </span>
      ),
    },
    {
      key: "business_key",
      header: "Business Key",
      minWidth: 155,
      sortValue: (m) => m.business_key ?? "",
      render: (m) => <span className="font-mono">{m.business_key ?? "—"}</span>,
    },
    {
      key: "attempt_count",
      header: "Attempts",
      align: "right",
      minWidth: 95,
      sortValue: (m) => m.attempt_count,
      render: (m) => <span className="font-mono tabular-nums">{m.attempt_count}</span>,
    },
    {
      key: "status",
      header: "Status",
      minWidth: 150,
      sortValue: (m) => m.status,
      render: (m) => <StatusBadge status={m.status} />,
    },
    {
      key: "updated_at",
      header: "Updated",
      minWidth: 165,
      sortValue: (m) => m.updated_at,
      render: (m) => (
        <span className="font-mono text-[12px]" style={{ color: "var(--pt-text-muted)" }}>
          {formatTime(m.updated_at)}
        </span>
      ),
    },
  ];

  return (
    <div className="space-y-5">
      <PageHeader
        title="Integration & Outbox Delivery Feed"
        subtitle="Messages passed between apps (like 'order.completed'). Failed ones wait safely in DLQ instead of disappearing."
        actions={
          <div className="pt-subcard flex items-center gap-3 px-3 py-1.5 font-mono text-[13px] tabular-nums">
            <span>
              Total: <strong>{rows.length}</strong>
            </span>
            <span>
              Dead-lettered:{" "}
              <strong style={{ color: dlqCount > 0 ? "var(--pt-err)" : "var(--pt-ok)" }}>
                {dlqCount}
              </strong>
            </span>
          </div>
        }
      />

      <Panel
        title="Message Delivery History"
        subtitle="Latest records ingested from integration-gateway"
      >
        <DataTable
          data={rows}
          columns={cols}
          rowKey={(m) => m.message_id}
          searchPlaceholder="Filter messages by ID, event, route, or key..."
          searchText={(m) =>
            `${m.message_id} ${m.event_type} ${m.source_service} ${m.target_service} ${m.business_key ?? ""} ${m.status}`
          }
          loading={msgsQuery.isLoading}
          error={msgsQuery.error ? (msgsQuery.error as Error).message : null}
          pageSize={15}
          defaultSortKey="updated_at"
          defaultSortDir="desc"
          emptyTitle="No asynchronous integration messages recorded yet"
          emptyDescription="Run an O2C, P2P, or M2P workflow with integration-gateway active."
          ariaLabel="Integration message delivery history"
        />
      </Panel>
    </div>
  );
}
