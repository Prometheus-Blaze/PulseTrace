import { useQuery } from "@tanstack/react-query";
import { ErrorBanner, Panel, formatTime } from "../components/ui";
import { api } from "../lib/api";

export function AuditPage() {
  const auditQuery = useQuery({ queryKey: ["audit"], queryFn: api.auditEvents });

  return (
    <div className="space-y-5">
      <div>
        <h1 className="text-lg font-semibold tracking-tight">Append-Only Audit Log</h1>
        <p className="text-xs" style={{ color: "var(--pt-text-muted)" }}>
          Immutable record of seeds, CMDB mutations, and future incident/approval/AI operations. No update or delete API endpoints exist.
        </p>
      </div>

      {auditQuery.error ? <ErrorBanner message={(auditQuery.error as Error).message} /> : null}

      <Panel title="Recorded Events" subtitle={`${(auditQuery.data ?? []).length} events loaded`}>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead>
              <tr className="border-b" style={{ borderColor: "var(--pt-border)", color: "var(--pt-text-muted)" }}>
                <th className="py-2 pr-3 font-medium">Timestamp</th>
                <th className="py-2 pr-3 font-medium">Action</th>
                <th className="py-2 pr-3 font-medium">Actor</th>
                <th className="py-2 pr-3 font-medium">Resource</th>
                <th className="py-2 font-medium">Details</th>
              </tr>
            </thead>
            <tbody>
              {(auditQuery.data ?? []).map((ev) => (
                <tr key={ev.id} className="border-b last:border-b-0" style={{ borderColor: "var(--pt-border)" }}>
                  <td className="py-2 pr-3 text-[11px]" style={{ color: "var(--pt-text-muted)" }}>
                    {formatTime(ev.occurred_at)}
                  </td>
                  <td className="py-2 pr-3 font-mono font-medium">{ev.action}</td>
                  <td className="py-2 pr-3 font-mono text-[11px]">
                    {ev.actor_type}:{ev.actor_id}
                  </td>
                  <td className="py-2 pr-3 font-mono text-[11px]">
                    {ev.resource_type}/{ev.resource_id}
                  </td>
                  <td className="py-2 font-mono text-[11px]" style={{ color: "var(--pt-text-muted)" }}>
                    {JSON.stringify(ev.details_json)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Panel>
    </div>
  );
}
