import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { DataTable, type DataTableColumn } from "../components/DataTable";
import { useToast } from "../components/Toast";
import { EmptyState, ErrorBanner, PageHeader, Panel, StatusBadge, formatTime } from "../components/ui";
import { api, type AlertItem } from "../lib/api";

const NEXT_STATUS_SUGGESTIONS: Record<string, string[]> = {
  New: ["Acknowledged", "Triaged", "Investigating"],
  Acknowledged: ["Triaged", "Assigned", "Investigating"],
  Triaged: ["Assigned", "Investigating"],
  Assigned: ["Investigating", "Mitigating"],
  Investigating: ["Mitigating", "Monitoring", "Resolved"],
  Mitigating: ["Monitoring", "Resolved"],
  Monitoring: ["Resolved"],
  Resolved: ["Closed", "Investigating"],
  Closed: ["Investigating"],
};

export function IncidentsPage() {
  const qc = useQueryClient();
  const { notify } = useToast();
  const [searchParams, setSearchParams] = useSearchParams();
  const selectedKey = searchParams.get("key") ?? "";
  const [statusFilter, setStatusFilter] = useState("");
  const [incSearch, setIncSearch] = useState("");
  const [commentText, setCommentText] = useState("");
  const [resolutionText, setResolutionText] = useState("");
  const [actionError, setActionError] = useState<string | null>(null);

  const incidentsQuery = useQuery({
    queryKey: ["incidents", statusFilter],
    queryFn: () => api.incidents(statusFilter || undefined),
    refetchInterval: 4000,
  });
  const alertsQuery = useQuery({
    queryKey: ["alerts"],
    queryFn: api.alerts,
    refetchInterval: 5000,
  });

  const filteredIncidents = (incidentsQuery.data ?? []).filter((item) => {
    const q = incSearch.trim().toLowerCase();
    if (!q) return true;
    return `${item.incident_key} ${item.title} ${item.affected_service} ${item.priority} ${item.severity}`
      .toLowerCase()
      .includes(q);
  });

  const activeKey = selectedKey || incidentsQuery.data?.[0]?.incident_key || "";
  const detailQuery = useQuery({
    queryKey: ["incident-detail", activeKey],
    queryFn: () => api.incidentDetail(activeKey),
    enabled: Boolean(activeKey),
    refetchInterval: 4000,
  });

  const detectMut = useMutation({
    mutationFn: () => api.runDetection(5),
    onSuccess: (res) => {
      setActionError(null);
      notify(`Anomaly detection completed: ${res.anomalies_detected} signal(s) found.`, "info");
      qc.invalidateQueries({ queryKey: ["incidents"] });
      qc.invalidateQueries({ queryKey: ["alerts"] });
      if (res.incident_keys.length > 0) {
        setSearchParams({ key: res.incident_keys[0] });
      }
    },
    onError: (e: Error) => setActionError(e.message),
  });

  const transitionMut = useMutation({
    mutationFn: (toStatus: string) =>
      api.transitionIncident(activeKey, {
        to_status: toStatus,
        resolution_summary: toStatus === "Resolved" && resolutionText ? resolutionText : undefined,
      }),
    onSuccess: (_res, toStatus) => {
      setActionError(null);
      notify(`Incident ${activeKey} transitioned to ${toStatus}.`);
      qc.invalidateQueries({ queryKey: ["incidents"] });
      qc.invalidateQueries({ queryKey: ["incident-detail", activeKey] });
      qc.invalidateQueries({ queryKey: ["alerts"] });
    },
    onError: (e: Error) => setActionError(e.message),
  });

  const commentMut = useMutation({
    mutationFn: () => api.commentIncident(activeKey, commentText),
    onSuccess: () => {
      setCommentText("");
      notify("Investigation note posted.");
      qc.invalidateQueries({ queryKey: ["incident-detail", activeKey] });
    },
    onError: (e: Error) => setActionError(e.message),
  });

  const reanalyzeMut = useMutation({
    mutationFn: () => api.reanalyzeIncident(activeKey),
    onSuccess: () => {
      notify("Root-cause analysis refreshed.", "info");
      qc.invalidateQueries({ queryKey: ["incident-detail", activeKey] });
    },
    onError: (e: Error) => setActionError(e.message),
  });

  const detail = detailQuery.data;
  const inc = detail?.incident;

  const alertCols: DataTableColumn<AlertItem>[] = [
    {
      key: "alert_key",
      header: "Alert ID",
      minWidth: 170,
      sortValue: (a) => a.alert_key,
      render: (a) => <span className="font-mono text-[12.5px] font-bold">{a.alert_key}</span>,
    },
    {
      key: "source_service",
      header: "Service",
      minWidth: 160,
      sortValue: (a) => a.source_service,
      render: (a) => <span className="font-mono text-[12.5px]">{a.source_service}</span>,
    },
    {
      key: "title",
      header: "Signal",
      minWidth: 260,
      sortValue: (a) => a.title,
      render: (a) => (
        <div>
          <div className="text-[13px] font-medium">{a.title}</div>
          <div className="font-mono text-[11.5px] tabular-nums" style={{ color: "var(--pt-text-muted)" }}>
            {a.metric_name}: {a.observed_value} (thr {a.threshold_value}) · ×{a.occurrence_count}
          </div>
        </div>
      ),
    },
    {
      key: "status",
      header: "Status",
      minWidth: 120,
      sortValue: (a) => a.status,
      render: (a) => <StatusBadge status={a.status} />,
    },
    {
      key: "incident",
      header: "Incident",
      align: "right",
      minWidth: 115,
      render: (a) =>
        a.incident_key ? (
          <button
            type="button"
            onClick={() => setSearchParams({ key: a.incident_key! })}
            className="font-mono text-[12.5px] font-semibold hover:underline"
            style={{ color: "var(--pt-accent)" }}
          >
            {a.incident_key}
          </button>
        ) : (
          <span style={{ color: "var(--pt-text-muted)" }}>—</span>
        ),
    },
  ];

  return (
    <div className="space-y-5">
      <PageHeader
        title="Incident Management & RCA Workspace"
        subtitle="Every outage in one place — repeat warnings get grouped together, and PulseTrace explains what probably broke and why."
        actions={
          <>
            <select
              aria-label="Filter incident status"
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              className="pt-select w-auto min-w-[150px]"
            >
              <option value="">All Statuses</option>
              {[
                "New",
                "Acknowledged",
                "Triaged",
                "Assigned",
                "Investigating",
                "Mitigating",
                "Monitoring",
                "Resolved",
                "Closed",
              ].map((s) => (
                <option key={s} value={s}>
                  {s}
                </option>
              ))}
            </select>
            <button
              type="button"
              onClick={() => detectMut.mutate()}
              disabled={detectMut.isPending}
              className="pt-btn pt-btn-primary"
            >
              {detectMut.isPending ? "Scanning..." : "Run Anomaly Detection"}
            </button>
          </>
        }
      />

      {actionError ? <ErrorBanner message={actionError} /> : null}

      <div className="grid gap-5 xl:grid-cols-12">
        <div className="space-y-4 xl:col-span-4">
          <Panel
            title="Incidents"
            subtitle={`${(incidentsQuery.data ?? []).length} tracked · ${(alertsQuery.data ?? []).filter((a) => a.status !== "resolved").length} open alerts`}
          >
            <input
              type="search"
              value={incSearch}
              onChange={(e) => setIncSearch(e.target.value)}
              placeholder="Search incidents..."
              aria-label="Search incidents"
              className="pt-input mb-3"
            />
            {filteredIncidents.length === 0 ? (
              <EmptyState
                title="No matching incidents"
                description="Inject a fault in Simulation Lab and run Anomaly Detection."
              />
            ) : (
              <div className="space-y-2">
                {filteredIncidents.map((item) => {
                  const selected = item.incident_key === activeKey;
                  return (
                    <button
                      key={item.incident_key}
                      type="button"
                      onClick={() => setSearchParams({ key: item.incident_key })}
                      className="w-full cursor-pointer rounded border p-3 text-left transition-colors"
                      style={{
                        backgroundColor: selected ? "var(--pt-accent-soft)" : "var(--pt-surface-muted)",
                        borderColor: selected ? "var(--pt-accent)" : "var(--pt-border)",
                      }}
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex items-center gap-1.5">
                          <span className="font-mono text-[13.5px] font-bold">{item.incident_key}</span>
                          <span
                            className="rounded px-1.5 py-0.5 font-mono text-[11px] font-semibold"
                            style={{ backgroundColor: "var(--pt-neutral-bg)", color: "var(--pt-neutral)" }}
                          >
                            {item.priority}
                          </span>
                        </div>
                        <StatusBadge status={item.status} />
                      </div>
                      <div className="mt-1.5 line-clamp-2 text-[13.5px] font-medium">{item.title}</div>
                      <div
                        className="mt-1 flex items-center justify-between text-[12px]"
                        style={{ color: "var(--pt-text-muted)" }}
                      >
                        <span className="font-mono">{item.affected_service}</span>
                        <span>severity: {item.severity}</span>
                      </div>
                    </button>
                  );
                })}
              </div>
            )}
          </Panel>
        </div>

        <div className="space-y-4 xl:col-span-8">
          {inc ? (
            <>
              <Panel
                title={`${inc.incident_key} — ${inc.title}`}
                subtitle={`Team: ${inc.assigned_team ?? "Unassigned"} · Service: ${inc.affected_service} · Priority: ${inc.priority} · Severity: ${inc.severity}`}
                actions={<StatusBadge status={inc.status} />}
              >
                <p className="text-[14px]" style={{ color: "var(--pt-text-secondary)" }}>
                  {inc.description}
                </p>

                <div className="mt-3 flex flex-wrap gap-1.5">
                  {inc.affected_processes.map((p) => (
                    <span
                      key={p}
                      className="rounded border px-2 py-0.5 font-mono text-[11.5px] font-medium"
                      style={{
                        borderColor: "var(--pt-accent-border)",
                        backgroundColor: "var(--pt-accent-soft)",
                        color: "var(--pt-accent)",
                      }}
                    >
                      Process: {p}
                    </span>
                  ))}
                  {inc.affected_services.map((s) => (
                    <span
                      key={s}
                      className="rounded px-2 py-0.5 font-mono text-[11.5px]"
                      style={{
                        backgroundColor: "var(--pt-neutral-bg)",
                        color: "var(--pt-neutral)",
                      }}
                    >
                      {s}
                    </span>
                  ))}
                </div>

                <div
                  className="pt-subcard mt-3 flex flex-wrap items-center gap-2 p-2.5 text-[12px]"
                >
                  <span
                    className="font-bold uppercase tracking-wide"
                    style={{ color: "var(--pt-text-muted)" }}
                  >
                    Cross-Links:
                  </span>
                  <Link
                    to="/problems"
                    className="pt-btn pt-btn-secondary pt-btn-sm font-mono"
                    style={{ color: "var(--pt-accent)" }}
                  >
                    Problem: {inc.problem_key ?? "Link Problem"}
                  </Link>
                  <Link
                    to="/changes"
                    className="pt-btn pt-btn-secondary pt-btn-sm font-mono"
                    style={{ color: "var(--pt-accent)" }}
                  >
                    Change: {inc.related_change_key ?? "Inspect Changes"}
                  </Link>
                  <Link
                    to="/runbooks"
                    className="pt-btn pt-btn-secondary pt-btn-sm font-mono"
                    style={{ color: "var(--pt-accent)" }}
                  >
                    Runbook: {inc.recommended_runbook_key ?? "Open Runbooks"}
                  </Link>
                  <Link
                    to={`/pulseql?q=${encodeURIComponent(
                      `FIND traces WHERE service = ${inc.affected_service} DURING last 30 minutes ORDER BY duration_ms DESC LIMIT 20`
                    )}`}
                    className="pt-btn pt-btn-secondary pt-btn-sm font-mono"
                    style={{ color: "var(--pt-accent)" }}
                  >
                    Investigate in PulseQL →
                  </Link>
                  <Link
                    to="/observability"
                    className="pt-btn pt-btn-secondary pt-btn-sm font-mono"
                    style={{ color: "var(--pt-accent)" }}
                  >
                    Live Traces →
                  </Link>
                  <Link
                    to="/processes"
                    className="pt-btn pt-btn-secondary pt-btn-sm font-mono"
                    style={{ color: "var(--pt-accent)" }}
                  >
                    Business Transactions →
                  </Link>
                </div>

                <div
                  className="mt-4 flex flex-wrap items-center gap-2 border-t pt-3"
                  style={{ borderColor: "var(--pt-border)" }}
                >
                  <span className="pt-label">Transition:</span>
                  {(NEXT_STATUS_SUGGESTIONS[inc.status] ?? []).map((st) => (
                    <button
                      key={st}
                      type="button"
                      onClick={() => transitionMut.mutate(st)}
                      disabled={transitionMut.isPending}
                      className="pt-btn pt-btn-secondary pt-btn-sm"
                    >
                      → {st}
                    </button>
                  ))}
                  <button
                    type="button"
                    onClick={() => reanalyzeMut.mutate()}
                    disabled={reanalyzeMut.isPending}
                    className="pt-btn pt-btn-secondary pt-btn-sm ml-auto"
                  >
                    Re-run RCA
                  </button>
                </div>

                {["Mitigating", "Monitoring", "Investigating"].includes(inc.status) ? (
                  <div className="mt-3">
                    <label className="block space-y-1">
                      <span className="pt-label">Resolution Summary (optional)</span>
                      <input
                        type="text"
                        value={resolutionText}
                        onChange={(e) => setResolutionText(e.target.value)}
                        placeholder="Summarize mitigation applied before marking Resolved..."
                        className="pt-input"
                      />
                    </label>
                  </div>
                ) : null}
              </Panel>

              {inc.rca_summary ? (
                <Panel
                  title="Explainable Root-Cause Analysis"
                  subtitle="Built strictly from real timings, call paths, and order records — never peeks at the injected fault answer"
                >
                  <div className="space-y-4 text-[13.5px]">
                    {(inc.rca_summary.suspected_causes ?? []).length > 0 ? (
                      <div className="space-y-2.5">
                        {inc.rca_summary.suspected_causes?.map((c) => {
                          const scorePct = Math.min(100, Math.max(0, Number(c.confidence_score)));
                          return (
                            <div key={`${c.rank}-${c.service}`} className="pt-subcard p-3">
                              <div className="flex flex-wrap items-center justify-between gap-2">
                                <span className="text-[14px] font-bold">
                                  #{c.rank} {c.summary}
                                </span>
                                <span
                                  className="font-mono text-[13px] font-bold tabular-nums"
                                  style={{ color: "var(--pt-accent)" }}
                                >
                                  Score {c.confidence_score}
                                </span>
                              </div>
                              <div
                                className="mt-2 h-1.5 w-full overflow-hidden rounded-full"
                                style={{ backgroundColor: "var(--pt-neutral-bg)" }}
                                aria-hidden="true"
                              >
                                <div
                                  className="h-full rounded-full"
                                  style={{
                                    width: `${scorePct}%`,
                                    backgroundColor: c.rank === 1 ? "var(--pt-accent)" : "var(--pt-border-strong)",
                                  }}
                                />
                              </div>
                              <ul
                                className="mt-2 list-disc space-y-0.5 pl-5 text-[13px]"
                                style={{ color: "var(--pt-text-secondary)" }}
                              >
                                {c.evidence.map((ev) => (
                                  <li key={ev}>{ev}</li>
                                ))}
                              </ul>
                            </div>
                          );
                        })}
                      </div>
                    ) : null}

                    <div className="grid gap-3 md:grid-cols-2">
                      {(inc.rca_summary.observed_facts ?? []).length > 0 ? (
                        <div className="pt-subcard p-3">
                          <div className="text-[13px] font-bold">Directly Observed Facts</div>
                          <ul
                            className="mt-1.5 list-disc space-y-1 pl-4 text-[12.5px]"
                            style={{ color: "var(--pt-text-secondary)" }}
                          >
                            {inc.rca_summary.observed_facts?.map((f) => (
                              <li key={f}>{f}</li>
                            ))}
                          </ul>
                        </div>
                      ) : null}

                      {(inc.rca_summary.unverified_hypotheses ?? []).length > 0 ? (
                        <div
                          className="rounded border p-3"
                          style={{
                            backgroundColor: "var(--pt-warn-bg)",
                            borderColor: "var(--pt-warn-border)",
                            color: "var(--pt-warn)",
                          }}
                        >
                          <div className="text-[13px] font-bold">
                            Unverified Hypotheses (Correlation Only)
                          </div>
                          <ul className="mt-1.5 list-disc space-y-1 pl-4 text-[12.5px]">
                            {inc.rca_summary.unverified_hypotheses?.map((h) => (
                              <li key={h}>{h}</li>
                            ))}
                          </ul>
                        </div>
                      ) : null}
                    </div>

                    {(inc.rca_summary.observed_business_impact ?? []).length > 0 ? (
                      <div className="pt-subcard p-3">
                        <div className="text-[13px] font-bold">
                          Observed Business Process Impact (Transaction-Verified)
                        </div>
                        <div className="mt-2 space-y-1.5">
                          {inc.rca_summary.observed_business_impact?.map((imp) => (
                            <div key={imp.process_code} className="text-[12.5px]">
                              <span className="font-mono font-bold">{imp.process_code}</span> ·{" "}
                              {imp.observed_degradation} —{" "}
                              <span className="font-mono" style={{ color: "var(--pt-text-muted)" }}>
                                TXs: {imp.affected_transactions.slice(0, 6).join(", ")}
                              </span>
                            </div>
                          ))}
                        </div>
                      </div>
                    ) : null}
                  </div>
                </Panel>
              ) : null}

              <div className="grid gap-4 lg:grid-cols-2">
                <Panel title="Investigation Timeline" subtitle={`${(detail?.timeline ?? []).length} events`}>
                  <div className="divide-y text-[13px]" style={{ borderColor: "var(--pt-border)" }}>
                    {(detail?.timeline ?? []).map((ev) => (
                      <div key={ev.id} className="py-2">
                        <div
                          className="flex flex-wrap justify-between gap-2 font-mono text-[11.5px]"
                          style={{ color: "var(--pt-text-muted)" }}
                        >
                          <span className="font-semibold">{ev.event_type}</span>
                          <span>{formatTime(ev.occurred_at)}</span>
                        </div>
                        <div className="mt-0.5">{ev.summary}</div>
                      </div>
                    ))}
                  </div>
                </Panel>

                <Panel title="Operator Notes & Comments" subtitle={`${(detail?.comments ?? []).length} notes`}>
                  <div className="space-y-2 text-[13px]">
                    {(detail?.comments ?? []).length === 0 ? (
                      <EmptyState title="No operator notes yet" />
                    ) : (
                      (detail?.comments ?? []).map((c) => (
                        <div key={c.id} className="pt-subcard p-2.5">
                          <div
                            className="font-mono text-[11.5px]"
                            style={{ color: "var(--pt-text-muted)" }}
                          >
                            {c.author} · {formatTime(c.created_at)}
                          </div>
                          <div className="mt-1">{c.body}</div>
                        </div>
                      ))
                    )}
                  </div>
                  <div className="mt-3 flex gap-2">
                    <input
                      type="text"
                      value={commentText}
                      onChange={(e) => setCommentText(e.target.value)}
                      placeholder="Add investigation note..."
                      aria-label="Add investigation note"
                      className="pt-input flex-1"
                    />
                    <button
                      type="button"
                      onClick={() => commentText.trim() && commentMut.mutate()}
                      disabled={!commentText.trim() || commentMut.isPending}
                      className="pt-btn pt-btn-primary"
                    >
                      Post
                    </button>
                  </div>
                </Panel>
              </div>
            </>
          ) : (
            <Panel title="Incident Workspace">
              <EmptyState
                title="No incident selected"
                description="Select an incident from the list or run anomaly detection to inspect details."
              />
            </Panel>
          )}
        </div>
      </div>

      {/* Full-width Alert Inbox DataTable (zero nested scroll overlap) */}
      <Panel
        title="Deduplicated Alert Inbox"
        subtitle="Repeat warnings from the same service get merged into one row so alerts don't spam you"
      >
        <DataTable
          data={alertsQuery.data ?? []}
          columns={alertCols}
          rowKey={(a) => a.alert_key}
          searchPlaceholder="Filter alerts by ID, service, or metric..."
          searchText={(a) => `${a.alert_key} ${a.source_service} ${a.title} ${a.metric_name} ${a.status}`}
          pageSize={10}
          emptyTitle="No deduplicated alerts recorded"
          ariaLabel="Deduplicated Alert Inbox"
        />
      </Panel>
    </div>
  );
}
