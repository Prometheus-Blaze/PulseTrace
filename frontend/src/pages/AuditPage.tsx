import { useMutation, useQuery } from "@tanstack/react-query";
import { ShieldAlert, ShieldCheck } from "lucide-react";
import { ErrorBanner, Panel, formatTime } from "../components/ui";
import { api } from "../lib/api";

export function AuditPage() {
  const auditQuery = useQuery({ queryKey: ["audit"], queryFn: api.auditEvents });
  const verifyQuery = useQuery({
    queryKey: ["audit-verify"],
    queryFn: api.auditVerify,
  });

  const reverifyMut = useMutation({
    mutationFn: api.auditVerify,
    onSuccess: () => verifyQuery.refetch(),
  });

  const verify = reverifyMut.data ?? verifyQuery.data;

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-3xl font-bold font-semibold tracking-tight">
            Hash-Chained Append-Only Audit Log
          </h1>
          <p className="text-sm" style={{ color: "var(--pt-text-muted)" }}>
            Immutable SHA-256 hash-chained log across auth, RBAC, incidents, changes, runbooks, and PulseQL executions.
          </p>
        </div>

        <button
          type="button"
          onClick={() => reverifyMut.mutate()}
          disabled={reverifyMut.isPending}
          className="inline-flex items-center gap-2 rounded bg-sky-600 px-3.5 py-2 text-sm font-semibold text-white hover:bg-sky-700 disabled:opacity-50"
        >
          <ShieldCheck size={16} />
          {reverifyMut.isPending ? "Verifying Chain..." : "Verify Chain Integrity"}
        </button>
      </div>

      {auditQuery.error ? <ErrorBanner message={(auditQuery.error as Error).message} /> : null}
      {verifyQuery.error ? <ErrorBanner message={(verifyQuery.error as Error).message} /> : null}

      {verify ? (
        <div
          className={`flex flex-wrap items-start justify-between gap-3 rounded border p-4 text-sm ${
            verify.verified
              ? "border-emerald-500/40 bg-emerald-500/10"
              : "border-rose-500/50 bg-rose-500/15"
          }`}
        >
          <div className="flex items-start gap-2.5">
            {verify.verified ? (
              <ShieldCheck size={20} className="mt-0.5 shrink-0 text-emerald-400" />
            ) : (
              <ShieldAlert size={20} className="mt-0.5 shrink-0 text-rose-400" />
            )}
            <div>
              <div className="font-semibold">
                {verify.verified
                  ? `Cryptographic SHA-256 Chain Verified (${verify.chained_events} chained / ${verify.total_events_in_chain} total)`
                  : `TAMPERING DETECTED at Audit ID #${verify.broken_event_id} (${verify.broken_reason})`}
              </div>
              <div className="mt-1 text-xs" style={{ color: "var(--pt-text-muted)" }}>
                {verify.storage_notice}
              </div>
            </div>
          </div>
          {verify.latest_hash ? (
            <div className="font-mono text-xs" style={{ color: "var(--pt-text-muted)" }}>
              Seq #{verify.latest_sequence_no} · Head:{" "}
              <span className="font-semibold">{verify.latest_hash.slice(0, 20)}…</span>
            </div>
          ) : null}
        </div>
      ) : null}

      <Panel title="Recorded Events" subtitle={`${(auditQuery.data ?? []).length} events loaded`}>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead>
              <tr
                className="border-b"
                style={{ borderColor: "var(--pt-border)", color: "var(--pt-text-muted)" }}
              >
                <th className="py-2 pr-3 font-medium">Seq</th>
                <th className="py-2 pr-3 font-medium">Timestamp</th>
                <th className="py-2 pr-3 font-medium">Action</th>
                <th className="py-2 pr-3 font-medium">Actor</th>
                <th className="py-2 pr-3 font-medium">Resource</th>
                <th className="py-2 pr-3 font-medium">Event Hash</th>
                <th className="py-2 font-medium">Details</th>
              </tr>
            </thead>
            <tbody>
              {(auditQuery.data ?? []).map((ev) => (
                <tr
                  key={ev.id}
                  className="border-b last:border-b-0"
                  style={{ borderColor: "var(--pt-border)" }}
                >
                  <td className="py-2 pr-3 font-mono text-xs">#{ev.sequence_no}</td>
                  <td className="py-2 pr-3 text-xs" style={{ color: "var(--pt-text-muted)" }}>
                    {formatTime(ev.occurred_at)}
                  </td>
                  <td className="py-2 pr-3 font-mono font-medium">{ev.action}</td>
                  <td className="py-2 pr-3 font-mono text-xs">
                    {ev.actor_type}:{ev.actor_id}
                  </td>
                  <td className="py-2 pr-3 font-mono text-xs">
                    {ev.resource_type}/{ev.resource_id}
                  </td>
                  <td className="py-2 pr-3 font-mono text-xs" style={{ color: "var(--pt-text-muted)" }}>
                    {ev.event_hash ? `${ev.event_hash.slice(0, 12)}…` : "legacy"}
                  </td>
                  <td className="py-2 font-mono text-xs" style={{ color: "var(--pt-text-muted)" }}>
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
