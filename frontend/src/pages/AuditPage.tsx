import { useMutation, useQuery } from "@tanstack/react-query";
import { Download, ShieldAlert, ShieldCheck } from "lucide-react";
import { DataTable, type DataTableColumn } from "../components/DataTable";
import { useToast } from "../components/Toast";
import { ErrorBanner, PageHeader, Panel, formatTime } from "../components/ui";
import { api, type AuditEvent } from "../lib/api";

export function AuditPage() {
  const { notify } = useToast();
  const auditQuery = useQuery({ queryKey: ["audit"], queryFn: api.auditEvents });
  const verifyQuery = useQuery({
    queryKey: ["audit-verify"],
    queryFn: api.auditVerify,
  });

  const reverifyMut = useMutation({
    mutationFn: api.auditVerify,
    onSuccess: (res) => {
      verifyQuery.refetch();
      notify(
        res.verified
          ? `SHA-256 chain verified across ${res.chained_events} event(s).`
          : `Audit chain tampering detected at ID #${res.broken_event_id}!`,
        res.verified ? "ok" : "err"
      );
    },
  });

  const exportMut = useMutation({
    mutationFn: api.downloadAuditNdjson,
    onSuccess: (res) => {
      notify(
        `Exported ${res.exportedCount} audit event(s) (SHA-256: ${res.payloadSha256.slice(0, 12)}…, verified=${res.verified}).`,
        res.verified ? "ok" : "err"
      );
    },
    onError: (e: Error) => notify(e.message, "err"),
  });

  const verify = reverifyMut.data ?? verifyQuery.data;

  const cols: DataTableColumn<AuditEvent>[] = [
    {
      key: "seq",
      header: "Seq",
      minWidth: 75,
      sortValue: (ev) => ev.sequence_no ?? ev.id,
      render: (ev) => <span className="font-mono text-[12.5px] font-semibold">#{ev.sequence_no}</span>,
    },
    {
      key: "occurred_at",
      header: "Timestamp",
      minWidth: 165,
      sortValue: (ev) => ev.occurred_at,
      render: (ev) => (
        <span className="font-mono text-[12px]" style={{ color: "var(--pt-text-muted)" }}>
          {formatTime(ev.occurred_at)}
        </span>
      ),
    },
    {
      key: "action",
      header: "Action",
      minWidth: 195,
      sortValue: (ev) => ev.action,
      render: (ev) => <span className="font-mono text-[12.5px] font-bold">{ev.action}</span>,
    },
    {
      key: "actor",
      header: "Actor",
      minWidth: 195,
      sortValue: (ev) => `${ev.actor_type}:${ev.actor_id}`,
      render: (ev) => (
        <span className="font-mono text-[12px]">
          {ev.actor_type}:{ev.actor_id}
        </span>
      ),
    },
    {
      key: "resource",
      header: "Resource",
      minWidth: 205,
      sortValue: (ev) => `${ev.resource_type}/${ev.resource_id}`,
      render: (ev) => (
        <span className="font-mono text-[12px]">
          {ev.resource_type}/{ev.resource_id}
        </span>
      ),
    },
    {
      key: "event_hash",
      header: "Event Hash",
      minWidth: 135,
      render: (ev) => (
        <span className="font-mono text-[12px]" style={{ color: "var(--pt-text-muted)" }}>
          {ev.event_hash ? `${ev.event_hash.slice(0, 14)}…` : "legacy"}
        </span>
      ),
    },
    {
      key: "details",
      header: "Details",
      minWidth: 240,
      render: (ev) => (
        <span
          className="block max-w-[320px] truncate font-mono text-[11.5px]"
          style={{ color: "var(--pt-text-muted)" }}
          title={JSON.stringify(ev.details_json)}
        >
          {JSON.stringify(ev.details_json)}
        </span>
      ),
    },
  ];

  return (
    <div className="space-y-5">
      <PageHeader
        title="Hash-Chained Append-Only Audit Log"
        subtitle="Tamper-proof activity history covering logins, permissions, incidents, changes, runbooks, and PulseQL queries."
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => exportMut.mutate()}
              disabled={exportMut.isPending}
              className="pt-btn pt-btn-secondary"
            >
              <Download size={15} />
              {exportMut.isPending ? "Exporting..." : "Export NDJSON"}
            </button>
            <button
              type="button"
              onClick={() => reverifyMut.mutate()}
              disabled={reverifyMut.isPending}
              className="pt-btn pt-btn-primary"
            >
              <ShieldCheck size={16} />
              {reverifyMut.isPending ? "Verifying Chain..." : "Verify Chain Integrity"}
            </button>
          </div>
        }
      />

      {auditQuery.error ? <ErrorBanner message={(auditQuery.error as Error).message} /> : null}
      {verifyQuery.error ? <ErrorBanner message={(verifyQuery.error as Error).message} /> : null}

      {verify ? (
        <div
          role="status"
          className="flex flex-wrap items-start justify-between gap-3 rounded-md border p-4 text-[13.5px]"
          style={{
            backgroundColor: verify.verified ? "var(--pt-ok-bg)" : "var(--pt-err-bg)",
            borderColor: verify.verified ? "var(--pt-ok-border)" : "var(--pt-err-border)",
            color: verify.verified ? "var(--pt-ok)" : "var(--pt-err)",
          }}
        >
          <div className="flex items-start gap-2.5">
            {verify.verified ? (
              <ShieldCheck size={20} className="mt-0.5 shrink-0" aria-hidden="true" />
            ) : (
              <ShieldAlert size={20} className="mt-0.5 shrink-0" aria-hidden="true" />
            )}
            <div>
              <div className="font-bold">
                {verify.verified
                  ? `Cryptographic SHA-256 Chain Verified (${verify.chained_events} chained / ${verify.total_events_in_chain} total)`
                  : `TAMPERING DETECTED at Audit ID #${verify.broken_event_id} (${verify.broken_reason})`}
              </div>
              <div className="mt-1 text-[12.5px]" style={{ color: "var(--pt-text-secondary)" }}>
                {verify.storage_notice}
              </div>
            </div>
          </div>
          {verify.latest_hash ? (
            <div className="font-mono text-[12px]" style={{ color: "var(--pt-text-secondary)" }}>
              Seq #{verify.latest_sequence_no} · Head:{" "}
              <span className="font-bold">{verify.latest_hash.slice(0, 20)}…</span>
            </div>
          ) : null}
        </div>
      ) : null}

      <Panel title="Recorded Events" subtitle={`${(auditQuery.data ?? []).length} events loaded`}>
        <DataTable
          data={auditQuery.data ?? []}
          columns={cols}
          rowKey={(ev) => String(ev.id)}
          searchPlaceholder="Filter events by action, actor, or resource..."
          searchText={(ev) => `${ev.action} ${ev.actor_id} ${ev.resource_type} ${ev.resource_id}`}
          pageSize={15}
          defaultSortKey="seq"
          defaultSortDir="desc"
          emptyTitle="No audit events recorded"
          ariaLabel="Audit events"
        />
      </Panel>
    </div>
  );
}
