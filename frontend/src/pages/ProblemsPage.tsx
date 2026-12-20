import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { ErrorBanner, Panel, StatusBadge, formatTime } from "../components/ui";
import { api } from "../lib/api";

export function ProblemsPage() {
  const qc = useQueryClient();
  const [statusFilter, setStatusFilter] = useState("");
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
    onSuccess: () => {
      setError(null);
      setTitle("");
      setKnownError("");
      setRootCause("");
      setWorkaround("");
      setCorrectiveAction("");
      qc.invalidateQueries({ queryKey: ["problems"] });
      qc.invalidateQueries({ queryKey: ["incidents"] });
    },
    onError: (e: Error) => setError(e.message),
  });

  const statusMut = useMutation({
    mutationFn: ({ key, status }: { key: string; status: string }) =>
      api.updateProblem(key, { status }),
    onSuccess: () => {
      setError(null);
      qc.invalidateQueries({ queryKey: ["problems"] });
    },
    onError: (e: Error) => setError(e.message),
  });

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    if (!title.trim()) return;
    createMut.mutate();
  };

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-3xl font-bold tracking-tight">Problem Management &amp; Known Errors</h1>
          <p className="mt-0.5 text-base" style={{ color: "var(--pt-text-muted)" }}>
            Track recurring underlying defects, workarounds, permanent corrective actions, and linked incidents.
          </p>
        </div>
        <select
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
          className="rounded border px-3 py-1.5 text-sm"
          style={{ backgroundColor: "var(--pt-surface)", borderColor: "var(--pt-border)" }}
        >
          <option value="">All Statuses</option>
          {["Open", "Investigating", "KnownError", "Resolved", "Closed"].map((s) => (
            <option key={s} value={s}>
              {s}
            </option>
          ))}
        </select>
      </div>

      {error ? <ErrorBanner message={error} /> : null}
      {problemsQuery.error ? <ErrorBanner message={(problemsQuery.error as Error).message} /> : null}

      <div className="grid gap-5 xl:grid-cols-12">
        <div className="space-y-4 xl:col-span-8">
          <Panel
            title="Problem Records"
            subtitle={`${(problemsQuery.data ?? []).length} tracked underlying problems`}
          >
            <div className="space-y-3">
              {(problemsQuery.data ?? []).map((p) => (
                <div
                  key={p.problem_key}
                  className="rounded border p-4 text-sm"
                  style={{ backgroundColor: "var(--pt-bg)", borderColor: "var(--pt-border)" }}
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <span className="font-mono text-base font-bold">{p.problem_key}</span>
                      {p.known_error_ref ? (
                        <span className="rounded bg-amber-500/15 px-2 py-0.5 font-mono text-xs text-amber-400">
                          {p.known_error_ref}
                        </span>
                      ) : null}
                      <StatusBadge status={p.status} />
                    </div>
                    <span className="font-mono text-xs" style={{ color: "var(--pt-text-muted)" }}>
                      Recurrence: {p.recurrence_count} incident(s) · Updated {formatTime(p.updated_at)}
                    </span>
                  </div>

                  <div className="mt-1.5 text-base font-semibold">{p.title}</div>
                  {p.root_cause_summary ? (
                    <div className="mt-1" style={{ color: "var(--pt-text-muted)" }}>
                      <strong>Root Cause:</strong> {p.root_cause_summary}
                    </div>
                  ) : null}
                  {p.workaround ? (
                    <div className="mt-1" style={{ color: "var(--pt-text-muted)" }}>
                      <strong>Workaround:</strong> {p.workaround}
                    </div>
                  ) : null}
                  {p.corrective_action ? (
                    <div className="mt-1" style={{ color: "var(--pt-text-muted)" }}>
                      <strong>Corrective Action:</strong> {p.corrective_action}
                    </div>
                  ) : null}

                  <div className="mt-3 flex flex-wrap items-center justify-between gap-2 border-t pt-2.5" style={{ borderColor: "var(--pt-border)" }}>
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="text-xs" style={{ color: "var(--pt-text-muted)" }}>
                        Linked Incidents:
                      </span>
                      {p.linked_incident_keys.length === 0 ? (
                        <span className="text-xs" style={{ color: "var(--pt-text-muted)" }}>
                          None yet
                        </span>
                      ) : (
                        p.linked_incident_keys.map((ik) => (
                          <Link
                            key={ik}
                            to={`/incidents?key=${encodeURIComponent(ik)}`}
                            className="rounded border px-2 py-0.5 font-mono text-xs hover:bg-sky-500/10"
                            style={{ borderColor: "var(--pt-border)", color: "var(--pt-accent)" }}
                          >
                            {ik}
                          </Link>
                        ))
                      )}
                    </div>

                    <div className="flex gap-1.5">
                      {["KnownError", "Resolved", "Closed"].map((nextSt) =>
                        p.status !== nextSt ? (
                          <button
                            key={nextSt}
                            type="button"
                            onClick={() => statusMut.mutate({ key: p.problem_key, status: nextSt })}
                            className="rounded border px-2 py-0.5 text-xs hover:bg-sky-500/10"
                            style={{ borderColor: "var(--pt-border)" }}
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
          </Panel>
        </div>

        <div className="xl:col-span-4">
          <Panel title="Register New Problem Record" subtitle="Group recurring incidents under root cause">
            <form onSubmit={handleSubmit} className="space-y-3 text-sm">
              <label className="block">
                <span style={{ color: "var(--pt-text-muted)" }}>Title</span>
                <input
                  type="text"
                  required
                  value={title}
                  onChange={(e) => setTitle(e.target.value)}
                  placeholder="Recurring database lock contention..."
                  className="mt-1 w-full rounded border px-2.5 py-1.5"
                  style={{ backgroundColor: "var(--pt-bg)", borderColor: "var(--pt-border)" }}
                />
              </label>
              <label className="block">
                <span style={{ color: "var(--pt-text-muted)" }}>Primary Service</span>
                <select
                  value={targetSvc}
                  onChange={(e) => setTargetSvc(e.target.value)}
                  className="mt-1 w-full rounded border px-2.5 py-1.5"
                  style={{ backgroundColor: "var(--pt-bg)", borderColor: "var(--pt-border)" }}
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
              <label className="block">
                <span style={{ color: "var(--pt-text-muted)" }}>Link Existing Incident</span>
                <select
                  value={linkIncKey}
                  onChange={(e) => setLinkIncKey(e.target.value)}
                  className="mt-1 w-full rounded border px-2.5 py-1.5"
                  style={{ backgroundColor: "var(--pt-bg)", borderColor: "var(--pt-border)" }}
                >
                  <option value="">Optional...</option>
                  {(incidentsQuery.data ?? []).map((i) => (
                    <option key={i.incident_key} value={i.incident_key}>
                      {i.incident_key} ({i.affected_service})
                    </option>
                  ))}
                </select>
              </label>
              <label className="block">
                <span style={{ color: "var(--pt-text-muted)" }}>Known Error ID (optional)</span>
                <input
                  type="text"
                  value={knownError}
                  onChange={(e) => setKnownError(e.target.value)}
                  placeholder="KE-PAY-005"
                  className="mt-1 w-full rounded border px-2.5 py-1.5 font-mono"
                  style={{ backgroundColor: "var(--pt-bg)", borderColor: "var(--pt-border)" }}
                />
              </label>
              <label className="block">
                <span style={{ color: "var(--pt-text-muted)" }}>Root Cause Summary</span>
                <textarea
                  rows={2}
                  value={rootCause}
                  onChange={(e) => setRootCause(e.target.value)}
                  className="mt-1 w-full rounded border px-2.5 py-1.5"
                  style={{ backgroundColor: "var(--pt-bg)", borderColor: "var(--pt-border)" }}
                />
              </label>
              <label className="block">
                <span style={{ color: "var(--pt-text-muted)" }}>Workaround</span>
                <input
                  type="text"
                  value={workaround}
                  onChange={(e) => setWorkaround(e.target.value)}
                  className="mt-1 w-full rounded border px-2.5 py-1.5"
                  style={{ backgroundColor: "var(--pt-bg)", borderColor: "var(--pt-border)" }}
                />
              </label>
              <label className="block">
                <span style={{ color: "var(--pt-text-muted)" }}>Permanent Corrective Action</span>
                <input
                  type="text"
                  value={correctiveAction}
                  onChange={(e) => setCorrectiveAction(e.target.value)}
                  className="mt-1 w-full rounded border px-2.5 py-1.5"
                  style={{ backgroundColor: "var(--pt-bg)", borderColor: "var(--pt-border)" }}
                />
              </label>
              <button
                type="submit"
                disabled={createMut.isPending}
                className="w-full rounded bg-sky-600 px-3 py-2 font-semibold text-white hover:bg-sky-700"
              >
                Create Problem Record
              </button>
            </form>
          </Panel>
        </div>
      </div>
    </div>
  );
}
