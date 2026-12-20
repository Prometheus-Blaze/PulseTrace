import { useQuery } from "@tanstack/react-query";
import { ErrorBanner, Panel, StatusBadge, formatTime } from "../components/ui";
import { api } from "../lib/api";

export function IntegrationsPage() {
  const msgsQuery = useQuery({
    queryKey: ["integration-messages"],
    queryFn: api.integrationMessages,
    refetchInterval: 10000,
  });

  const rows = msgsQuery.data ?? [];
  const dlqCount = rows.filter((m) => m.status === "DEAD_LETTERED").length;

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <div>
          <h1 className="text-3xl font-bold font-semibold tracking-tight">Integration &amp; Outbox Delivery Feed</h1>
          <p className="text-sm" style={{ color: "var(--pt-text-muted)" }}>
            Live asynchronous messages routed via Integration Gateway (transactional outbox, retries, DLQ &amp; replay).
          </p>
        </div>
        <div className="font-mono text-sm">
          Total: <strong>{rows.length}</strong> · Dead-lettered:{" "}
          <strong style={{ color: dlqCount > 0 ? "var(--pt-err)" : "var(--pt-ok)" }}>{dlqCount}</strong>
        </div>
      </div>

      {msgsQuery.error ? <ErrorBanner message={(msgsQuery.error as Error).message} /> : null}

      <Panel title="Message Delivery History" subtitle="Latest records ingested from integration-gateway">
        {rows.length === 0 ? (
          <div className="py-6 text-center text-sm" style={{ color: "var(--pt-text-muted)" }}>
            No asynchronous integration messages recorded yet. Run an O2C/P2P/M2P workflow with{" "}
            <code className="font-mono">integration-gateway</code> active.
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead>
                <tr className="border-b" style={{ borderColor: "var(--pt-border)", color: "var(--pt-text-muted)" }}>
                  <th className="py-2 pr-3 font-medium">Message ID</th>
                  <th className="py-2 pr-3 font-medium">Event Type</th>
                  <th className="py-2 pr-3 font-medium">Route</th>
                  <th className="py-2 pr-3 font-medium">Business Key</th>
                  <th className="py-2 pr-3 font-medium">Attempts</th>
                  <th className="py-2 pr-3 font-medium">Status</th>
                  <th className="py-2 font-medium">Updated</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((m) => (
                  <tr key={m.message_id} className="border-b last:border-b-0" style={{ borderColor: "var(--pt-border)" }}>
                    <td className="py-2 pr-3 font-mono font-medium">{m.message_id}</td>
                    <td className="py-2 pr-3 font-mono">{m.event_type}</td>
                    <td className="py-2 pr-3 font-mono text-xs">
                      {m.source_service} → {m.target_service}
                    </td>
                    <td className="py-2 pr-3 font-mono">{m.business_key ?? "—"}</td>
                    <td className="py-2 pr-3 font-mono">{m.attempt_count}</td>
                    <td className="py-2 pr-3">
                      <StatusBadge status={m.status} />
                    </td>
                    <td className="py-2 text-xs" style={{ color: "var(--pt-text-muted)" }}>
                      {formatTime(m.updated_at)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Panel>
    </div>
  );
}
