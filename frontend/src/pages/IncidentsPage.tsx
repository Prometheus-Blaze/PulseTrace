import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { ErrorBanner, Panel, StatusBadge, formatTime } from "../components/ui";
import { api } from "../lib/api";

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
  const [searchParams, setSearchParams] = useSearchParams();
  const selectedKey = searchParams.get("key") ?? "";
  const [statusFilter, setStatusFilter] = useState("");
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
    onSuccess: () => {
      setActionError(null);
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
      qc.invalidateQueries({ queryKey: ["incident-detail", activeKey] });
    },
    onError: (e: Error) => setActionError(e.message),
  });

  const reanalyzeMut = useMutation({
    mutationFn: () => api.reanalyzeIncident(activeKey),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["incident-detail", activeKey] });
    },
    onError: (e: Error) => setActionError(e.message),
  });

  const detail = detailQuery.data;
  const inc = detail?.incident;

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-3xl font-bold font-semibold tracking-tight">Incident Management &amp; RCA Workspace</h1>
          <p className="mt-0.5 text-base" style={{ color: "var(--pt-text-muted)" }}>
            9-state enterprise incident lifecycle, deduplicated alerts, CMDB blast radius, and explainable root-cause evidence.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <select
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="rounded border px-2.5 py-1.5 text-sm"
            style={{ backgroundColor: "var(--pt-surface)", borderColor: "var(--pt-border)" }}
          >
            <option value="">All Statuses</option>
            {["New", "Acknowledged", "Triaged", "Assigned", "Investigating", "Mitigating", "Monitoring", "Resolved", "Closed"].map(
              (s) => (
                <option key={s} value={s}>
                  {s}
                </option>
              )
            )}
          </select>
          <button
            type="button"
            onClick={() => detectMut.mutate()}
            className="rounded bg-sky-600 px-3 py-1.5 text-sm font-medium text-white hover:bg-sky-700"
          >
            Run Anomaly Detection
          </button>
        </div>
      </div>

      {actionError ? <ErrorBanner message={actionError} /> : null}

      <div className="grid gap-5 lg:grid-cols-12">
        <div className="space-y-4 lg:col-span-4">
          <Panel
            title="Incidents"
            subtitle={`${(incidentsQuery.data ?? []).length} tracked · ${(alertsQuery.data ?? []).filter((a) => a.status !== "resolved").length} open alerts`}
          >
            {(incidentsQuery.data ?? []).length === 0 ? (
              <div className="py-6 text-center text-sm" style={{ color: "var(--pt-text-muted)" }}>
                No incidents recorded yet. Inject a fault in Simulation Lab and run Anomaly Detection.
              </div>
            ) : (
              <div className="space-y-2">
                {(incidentsQuery.data ?? []).map((item) => {
                  const selected = item.incident_key === activeKey;
                  return (
                    <button
                      key={item.incident_key}
                      type="button"
                      onClick={() => setSearchParams({ key: item.incident_key })}
                      className="w-full rounded border p-2.5 text-left text-sm transition-colors"
                      style={{
                        backgroundColor: selected ? "var(--pt-accent-soft)" : "var(--pt-bg)",
                        borderColor: selected ? "var(--pt-accent)" : "var(--pt-border)",
                      }}
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-mono font-semibold">{item.incident_key}</span>
                        <StatusBadge status={item.status} />
                      </div>
                      <div className="mt-1 line-clamp-2 font-medium">{item.title}</div>
                      <div className="mt-1 flex items-center justify-between text-xs" style={{ color: "var(--pt-text-muted)" }}>
                        <span className="font-mono">{item.affected_service}</span>
                        <span>
                          {item.priority} · {item.severity}
                        </span>
                      </div>
                    </button>
                  );
                })}
              </div>
            )}
          </Panel>

          <Panel title="Deduplicated Alerts" subtitle="Grouped by service & metric fingerprint">
            <div className="max-h-60 space-y-2 overflow-y-auto">
              {(alertsQuery.data ?? []).slice(0, 8).map((al) => (
                <div
                  key={al.alert_key}
                  className="rounded border p-2 text-sm"
                  style={{ backgroundColor: "var(--pt-bg)", borderColor: "var(--pt-border)" }}
                >
                  <div className="flex items-center justify-between">
                    <span className="font-mono font-semibold">{al.alert_key}</span>
                    <StatusBadge status={al.status} />
                  </div>
                  <div className="mt-0.5">{al.title}</div>
                  <div className="mt-0.5 font-mono text-xs" style={{ color: "var(--pt-text-muted)" }}>
                    {al.metric_name}: {al.observed_value} (thr {al.threshold_value}) · ×{al.occurrence_count}
                  </div>
                </div>
              ))}
            </div>
          </Panel>
        </div>

        <div className="space-y-4 lg:col-span-8">
          {inc ? (
            <>
              <Panel
                title={`${inc.incident_key} — ${inc.title}`}
                subtitle={`Team: ${inc.assigned_team ?? "Unassigned"} · Service: ${inc.affected_service}`}
                actions={<StatusBadge status={inc.status} />}
              >
                <p className="text-sm" style={{ color: "var(--pt-text-muted)" }}>
                  {inc.description}
                </p>

                <div className="mt-3 flex flex-wrap gap-2 text-sm">
                  {inc.affected_processes.map((p) => (
                    <span
                      key={p}
                      className="rounded border px-2 py-0.5 font-mono text-xs"
                      style={{ borderColor: "var(--pt-border)" }}
                    >
                      Process: {p}
                    </span>
                  ))}
                  {inc.affected_services.map((s) => (
                    <span
                      key={s}
                      className="rounded bg-slate-500/15 px-2 py-0.5 font-mono text-xs"
                    >
                      {s}
                    </span>
                  ))}
                </div>

                <div
                  className="mt-3 flex flex-wrap items-center gap-2 rounded border p-2.5 text-xs"
                  style={{ backgroundColor: "var(--pt-bg)", borderColor: "var(--pt-border)" }}
                >
                  <span className="font-semibold uppercase tracking-wide" style={{ color: "var(--pt-text-muted)" }}>
                    Cross-Links:
                  </span>
                  <Link
                    to="/problems"
                    className="rounded border px-2 py-0.5 font-mono hover:bg-sky-500/10"
                    style={{ borderColor: "var(--pt-border)", color: "var(--pt-accent)" }}
                  >
                    Problem: {inc.problem_key ?? "Link Problem"}
                  </Link>
                  <Link
                    to="/changes"
                    className="rounded border px-2 py-0.5 font-mono hover:bg-sky-500/10"
                    style={{ borderColor: "var(--pt-border)", color: "var(--pt-accent)" }}
                  >
                    Change: {inc.related_change_key ?? "Inspect Changes"}
                  </Link>
                  <Link
                    to="/runbooks"
                    className="rounded border px-2 py-0.5 font-mono hover:bg-sky-500/10"
                    style={{ borderColor: "var(--pt-border)", color: "var(--pt-accent)" }}
                  >
                    Runbook: {inc.recommended_runbook_key ?? "Open Runbooks"}
                  </Link>
                  <Link
                    to={`/pulseql?q=${encodeURIComponent(
                      `FIND traces WHERE service = ${inc.affected_service} DURING last 30 minutes ORDER BY duration_ms DESC LIMIT 20`
                    )}`}
                    className="rounded border px-2 py-0.5 font-mono hover:bg-sky-500/10"
                    style={{ borderColor: "var(--pt-border)", color: "var(--pt-accent)" }}
                  >
                    Investigate in PulseQL →
                  </Link>
                  <Link
                    to="/observability"
                    className="rounded border px-2 py-0.5 font-mono hover:bg-sky-500/10"
                    style={{ borderColor: "var(--pt-border)", color: "var(--pt-accent)" }}
                  >
                    Live Traces →
                  </Link>
                  <Link
                    to="/processes"
                    className="rounded border px-2 py-0.5 font-mono hover:bg-sky-500/10"
                    style={{ borderColor: "var(--pt-border)", color: "var(--pt-accent)" }}
                  >
                    Business Transactions →
                  </Link>
                </div>

                <div className="mt-4 flex flex-wrap items-center gap-2 border-t pt-3" style={{ borderColor: "var(--pt-border)" }}>
                  <span className="text-sm font-medium" style={{ color: "var(--pt-text-muted)" }}>
                    Transition:
                  </span>
                  {(NEXT_STATUS_SUGGESTIONS[inc.status] ?? []).map((st) => (
                    <button
                      key={st}
                      type="button"
                      onClick={() => transitionMut.mutate(st)}
                      className="rounded border px-2.5 py-1 text-sm font-medium hover:bg-sky-500/10"
                      style={{ borderColor: "var(--pt-border)" }}
                    >
                      → {st}
                    </button>
                  ))}
                  <button
                    type="button"
                    onClick={() => reanalyzeMut.mutate()}
                    className="ml-auto rounded border px-2.5 py-1 text-sm font-medium"
                    style={{ borderColor: "var(--pt-border)" }}
                  >
                    Re-run RCA
                  </button>
                </div>

                {["Mitigating", "Monitoring", "Investigating"].includes(inc.status) ? (
                  <div className="mt-3 flex gap-2">
                    <input
                      type="text"
                      value={resolutionText}
                      onChange={(e) => setResolutionText(e.target.value)}
                      placeholder="Resolution summary before marking Resolved..."
                      className="flex-1 rounded border px-2.5 py-1.5 text-sm"
                      style={{ backgroundColor: "var(--pt-bg)", borderColor: "var(--pt-border)" }}
                    />
                  </div>
                ) : null}
              </Panel>

              {inc.rca_summary ? (
                <Panel
                  title="Explainable Root-Cause Analysis"
                  subtitle="Derived exclusively from telemetry spans, CMDB graph, and business transactions (no ground-truth access)"
                >
                  <div className="space-y-3 text-sm">
                    {(inc.rca_summary.suspected_causes ?? []).length > 0 ? (
                      <div className="space-y-2">
                        {inc.rca_summary.suspected_causes?.map((c) => (
                          <div
                            key={`${c.rank}-${c.service}`}
                            className="rounded border p-2.5"
                            style={{ backgroundColor: "var(--pt-bg)", borderColor: "var(--pt-border)" }}
                          >
                            <div className="flex items-center justify-between">
                              <span className="font-semibold">
                                #{c.rank} {c.summary}
                              </span>
                              <span className="font-mono text-sky-400">
                                Score {c.confidence_score}
                              </span>
                            </div>
                            <ul className="mt-1 list-disc pl-4" style={{ color: "var(--pt-text-muted)" }}>
                              {c.evidence.map((ev) => (
                                <li key={ev}>{ev}</li>
                              ))}
                            </ul>
                          </div>
                        ))}
                      </div>
                    ) : null}

                    {(inc.rca_summary.observed_facts ?? []).length > 0 ? (
                      <div>
                        <div className="font-semibold">Directly Observed Facts</div>
                        <ul className="mt-1 list-disc pl-4" style={{ color: "var(--pt-text-muted)" }}>
                          {inc.rca_summary.observed_facts?.map((f) => (
                            <li key={f}>{f}</li>
                          ))}
                        </ul>
                      </div>
                    ) : null}

                    {(inc.rca_summary.observed_business_impact ?? []).length > 0 ? (
                      <div className="rounded border p-2.5" style={{ backgroundColor: "var(--pt-bg)", borderColor: "var(--pt-border)" }}>
                        <div className="font-semibold">Observed Business Process Impact (Transaction-Verified)</div>
                        <div className="mt-1.5 space-y-1.5">
                          {inc.rca_summary.observed_business_impact?.map((imp) => (
                            <div key={imp.process_code} className="text-xs">
                              <span className="font-mono font-bold">{imp.process_code}</span> ·{" "}
                              {imp.observed_degradation} —{" "}
                              <span className="font-mono" style={{ color: "var(--pt-text-muted)" }}>
                                TXs: {imp.affected_transactions.slice(0, 5).join(", ")}
                              </span>
                            </div>
                          ))}
                        </div>
                      </div>
                    ) : null}

                    {(inc.rca_summary.unverified_hypotheses ?? []).length > 0 ? (
                      <div>
                        <div className="font-semibold text-amber-400">Unverified Hypotheses</div>
                        <ul className="mt-1 list-disc pl-4 text-amber-300">
                          {inc.rca_summary.unverified_hypotheses?.map((h) => (
                            <li key={h}>{h}</li>
                          ))}
                        </ul>
                      </div>
                    ) : null}
                  </div>
                </Panel>
              ) : null}

              <div className="grid gap-4 lg:grid-cols-2">
                <Panel title="Investigation Timeline">
                  <div className="max-h-60 space-y-2 overflow-y-auto text-sm">
                    {(detail?.timeline ?? []).map((ev) => (
                      <div key={ev.id} className="border-b pb-2 last:border-b-0" style={{ borderColor: "var(--pt-border)" }}>
                        <div className="flex justify-between font-mono text-xs" style={{ color: "var(--pt-text-muted)" }}>
                          <span>{ev.event_type}</span>
                          <span>{formatTime(ev.occurred_at)}</span>
                        </div>
                        <div className="mt-0.5">{ev.summary}</div>
                      </div>
                    ))}
                  </div>
                </Panel>

                <Panel title="Operator Notes &amp; Comments">
                  <div className="max-h-40 space-y-2 overflow-y-auto text-sm">
                    {(detail?.comments ?? []).map((c) => (
                      <div key={c.id} className="rounded border p-2" style={{ borderColor: "var(--pt-border)" }}>
                        <div className="font-mono text-xs" style={{ color: "var(--pt-text-muted)" }}>
                          {c.author} · {formatTime(c.created_at)}
                        </div>
                        <div className="mt-0.5">{c.body}</div>
                      </div>
                    ))}
                  </div>
                  <div className="mt-3 flex gap-2">
                    <input
                      type="text"
                      value={commentText}
                      onChange={(e) => setCommentText(e.target.value)}
                      placeholder="Add investigation note..."
                      className="flex-1 rounded border px-2.5 py-1.5 text-sm"
                      style={{ backgroundColor: "var(--pt-bg)", borderColor: "var(--pt-border)" }}
                    />
                    <button
                      type="button"
                      onClick={() => commentText.trim() && commentMut.mutate()}
                      className="rounded bg-sky-600 px-3 py-1.5 text-sm font-medium text-white"
                    >
                      Post
                    </button>
                  </div>
                </Panel>
              </div>
            </>
          ) : (
            <Panel title="Incident Workspace">
              <div className="py-10 text-center text-sm" style={{ color: "var(--pt-text-muted)" }}>
                Select an incident from the list or run anomaly detection to inspect details.
              </div>
            </Panel>
          )}
        </div>
      </div>
    </div>
  );
}
