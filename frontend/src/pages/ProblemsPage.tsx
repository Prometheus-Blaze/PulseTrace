import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { useToast } from "../components/Toast";
import { EmptyState, ErrorBanner, PageHeader, Panel, StatusBadge, formatTime } from "../components/ui";
import { api } from "../lib/api";

export function ProblemsPage() {
  const qc = useQueryClient();
  const { notify } = useToast();
  const [statusFilter, setStatusFilter] = useState("");
  const [search, setSearch] = useState("");
  const [title, setTitle] = useState("");
  const [knownError, setKnownError] = useState("");
  const [rootCause, setRootCause] = useState("");
  const [workaround, setWorkaround] = useState("");
  const [correctiveAction, setCorrectiveAction] = useState("");
  const [targetSvc, setTargetSvc] = useState("payment-service");
  const [linkIncKey, setLinkIncKey] = useState("");
  const [error, setError] = useState<string | null>(null);

  const problemsQuery = useQuery({
    queryKey: ["problems", statusFilter],
    queryFn: () => api.problems(statusFilter || undefined),
    refetchInterval: 6000,
  });
  const incidentsQuery = useQuery({
    queryKey: ["incidents-for-problems"],
    queryFn: () => api.incidents(),
  });

  const createMut = useMutation({
    mutationFn: () =>
      api.createProblem({
        title,
        known_error_ref: knownError || null,
        root_cause_summary: rootCause,
        workaround,
        corrective_action: correctiveAction,
        affected_services: [targetSvc],
        affected_processes: ["ORDER_TO_CASH"],
        linked_incident_keys: linkIncKey ? [linkIncKey] : [],
      }),
    onSuccess: (res) => {
      setError(null);
      setTitle("");
      setKnownError("");
      setRootCause("");
      setWorkaround("");
      setCorrectiveAction("");
      notify(`Problem record ${res.problem_key} created.`);
      qc.invalidateQueries({ queryKey: ["problems"] });
      qc.invalidateQueries({ queryKey: ["incidents"] });
    },
    onError: (e: Error) => setError(e.message),
  });

  const statusMut = useMutation({
    mutationFn: ({ key, status }: { key: string; status: string }) =>
      api.updateProblem(key, { status }),
    onSuccess: (_r, vars) => {
      setError(null);
      notify(`Problem ${vars.key} updated to ${vars.status}.`);
      qc.invalidateQueries({ queryKey: ["problems"] });
    },
    onError: (e: Error) => setError(e.message),
  });

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    if (!title.trim()) return;
    createMut.mutate();
  };

  const rows = (problemsQuery.data ?? []).filter((p) => {
    const q = search.trim().toLowerCase();
    if (!q) return true;
    return `${p.problem_key} ${p.title} ${p.known_error_ref ?? ""} ${p.status}`
      .toLowerCase()
      .includes(q);
  });

  return (
    <div className="space-y-5">
      <PageHeader
        title="Problem Management & Known Errors"
        subtitle="For issues that keep coming back — group repeat incidents under one record, note the workaround, and track the real fix."
        actions={
          <select
            aria-label="Filter problem status"
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="pt-select w-auto min-w-[155px]"
          >
            <option value="">All Statuses</option>
            {["Open", "Investigating", "KnownError", "Resolved", "Closed"].map((s) => (
              <option key={s} value={s}>
                {s}
              </option>
            ))}
          </select>
        }
      />

      {error ? <ErrorBanner message={error} /> : null}
      {problemsQuery.error ? <ErrorBanner message={(problemsQuery.error as Error).message} /> : null}

      <div className="grid gap-5 xl:grid-cols-12">
        <div className="xl:col-span-8">
          <Panel
            title="Problem Records"
            subtitle={`${(problemsQuery.data ?? []).length} tracked underlying problems`}
            actions={
              <input
                type="search"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Search problems or KE IDs..."
                aria-label="Search problem records"
                className="pt-input w-56"
              />
            }
          >
            {rows.length === 0 ? (
              <EmptyState title="No matching problem records" />
            ) : (
              <div className="space-y-3">
                {rows.map((p) => (
                  <div key={p.problem_key} className="pt-subcard p-4 text-[13.5px]">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="font-mono text-[14.5px] font-bold">{p.problem_key}</span>
                        {p.known_error_ref ? (
                          <span
                            className="rounded border px-2 py-0.5 font-mono text-[11.5px] font-semibold"
                            style={{
                              backgroundColor: "var(--pt-warn-bg)",
                              color: "var(--pt-warn)",
                              borderColor: "var(--pt-warn-border)",
                            }}
                          >
                            {p.known_error_ref}
                          </span>
                        ) : null}
                        <StatusBadge status={p.status} />
                      </div>
                      <span className="font-mono text-[12px]" style={{ color: "var(--pt-text-muted)" }}>
                        Recurrence: {p.recurrence_count} · Updated {formatTime(p.updated_at)}
                      </span>
                    </div>

                    <div className="mt-1.5 text-[14.5px] font-semibold">{p.title}</div>
                    {p.root_cause_summary ? (
                      <div className="mt-1 text-[13px]" style={{ color: "var(--pt-text-secondary)" }}>
                        <strong>Root Cause:</strong> {p.root_cause_summary}
                      </div>
                    ) : null}
                    {p.workaround ? (
                      <div className="mt-1 text-[13px]" style={{ color: "var(--pt-text-secondary)" }}>
                        <strong>Workaround:</strong> {p.workaround}
                      </div>
                    ) : null}
                    {p.corrective_action ? (
                      <div className="mt-1 text-[13px]" style={{ color: "var(--pt-text-secondary)" }}>
                        <strong>Corrective Action:</strong> {p.corrective_action}
                      </div>
                    ) : null}

                    <div
                      className="mt-3 flex flex-wrap items-center justify-between gap-2 border-t pt-2.5"
                      style={{ borderColor: "var(--pt-border)" }}
                    >
                      <div className="flex flex-wrap items-center gap-1.5">
                        <span className="text-[12px]" style={{ color: "var(--pt-text-muted)" }}>
                          Linked Incidents:
                        </span>
                        {p.linked_incident_keys.length === 0 ? (
                          <span className="text-[12px]" style={{ color: "var(--pt-text-muted)" }}>
                            None yet
                          </span>
                        ) : (
                          p.linked_incident_keys.map((ik) => (
                            <Link
                              key={ik}
                              to={`/incidents?key=${encodeURIComponent(ik)}`}
                              className="pt-btn pt-btn-secondary pt-btn-sm font-mono"
                              style={{ color: "var(--pt-accent)" }}
                            >
                              {ik}
                            </Link>
                          ))
                        )}
                      </div>

                      <div className="flex flex-wrap gap-1.5">
                        {["KnownError", "Resolved", "Closed"].map((nextSt) =>
                          p.status !== nextSt ? (
                            <button
                              key={nextSt}
                              type="button"
                              onClick={() => statusMut.mutate({ key: p.problem_key, status: nextSt })}
                              className="pt-btn pt-btn-secondary pt-btn-sm"
                            >
                              Mark {nextSt}
                            </button>
                          ) : null
                        )}
                      </div>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </Panel>
        </div>

        <div className="xl:col-span-4">
          <Panel title="Register New Problem Record" subtitle="Group recurring incidents under root cause">
            <form onSubmit={handleSubmit} className="space-y-3">
              <label className="block space-y-1">
                <span className="pt-label">Title</span>
                <input
                  type="text"
                  required
                  value={title}
                  onChange={(e) => setTitle(e.target.value)}
                  placeholder="Recurring database lock contention..."
                  className="pt-input"
                />
              </label>
              <label className="block space-y-1">
                <span className="pt-label">Primary Service</span>
                <select
                  value={targetSvc}
                  onChange={(e) => setTargetSvc(e.target.value)}
                  className="pt-select font-mono"
                >
                  {[
                    "payment-service",
                    "order-service",
                    "inventory-service",
                    "warehouse-service",
                    "finance-service",
                    "integration-gateway",
                    "api-gateway",
                  ].map((s) => (
                    <option key={s} value={s}>
                      {s}
                    </option>
                  ))}
                </select>
              </label>
              <label className="block space-y-1">
                <span className="pt-label">Link Existing Incident</span>
                <select
                  value={linkIncKey}
                  onChange={(e) => setLinkIncKey(e.target.value)}
                  className="pt-select"
                >
                  <option value="">Optional...</option>
                  {(incidentsQuery.data ?? []).map((i) => (
                    <option key={i.incident_key} value={i.incident_key}>
                      {i.incident_key} ({i.affected_service})
                    </option>
                  ))}
                </select>
              </label>
              <label className="block space-y-1">
                <span className="pt-label">Known Error ID (optional)</span>
                <input
                  type="text"
                  value={knownError}
                  onChange={(e) => setKnownError(e.target.value)}
                  placeholder="KE-PAY-005"
                  className="pt-input font-mono"
                />
              </label>
              <label className="block space-y-1">
                <span className="pt-label">Root Cause Summary</span>
                <textarea
                  rows={2}
                  value={rootCause}
                  onChange={(e) => setRootCause(e.target.value)}
                  className="pt-textarea"
                />
              </label>
              <label className="block space-y-1">
                <span className="pt-label">Workaround</span>
                <input
                  type="text"
                  value={workaround}
                  onChange={(e) => setWorkaround(e.target.value)}
                  className="pt-input"
                />
              </label>
              <label className="block space-y-1">
                <span className="pt-label">Permanent Corrective Action</span>
                <input
                  type="text"
                  value={correctiveAction}
                  onChange={(e) => setCorrectiveAction(e.target.value)}
                  className="pt-input"
                />
              </label>
              <button type="submit" disabled={createMut.isPending} className="pt-btn pt-btn-primary w-full">
                Create Problem Record
              </button>
            </form>
          </Panel>
        </div>
      </div>
    </div>
  );
}
