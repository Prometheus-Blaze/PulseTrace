import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { ErrorBanner, Panel, StatusBadge, formatTime } from "../components/ui";
import { api } from "../lib/api";

export function RunbooksPage() {
  const qc = useQueryClient();
  const [title, setTitle] = useState("");
  const [targetSvc, setTargetSvc] = useState("payment-service");
  const [actionCode, setActionCode] = useState("CHECK_SERVICE_HEALTH");
  const [requiresApproval, setRequiresApproval] = useState(true);
  const [selectedIncident, setSelectedIncident] = useState("");
  const [error, setError] = useState<string | null>(null);

  const actionsQuery = useQuery({ queryKey: ["runbook-actions"], queryFn: api.runbookActions });
  const runbooksQuery = useQuery({
    queryKey: ["runbooks"],
    queryFn: api.runbooks,
    refetchInterval: 4000,
  });
  const incidentsQuery = useQuery({
    queryKey: ["incidents-rbk"],
    queryFn: () => api.incidents(),
  });

  const invalidate = () => {
    setError(null);
    qc.invalidateQueries({ queryKey: ["runbooks"] });
    qc.invalidateQueries({ queryKey: ["faults"] });
    qc.invalidateQueries({ queryKey: ["incidents"] });
  };

  const createMut = useMutation({
    mutationFn: () =>
      api.createRunbook({
        title,
        version: "1.0.0",
        risk_level: requiresApproval ? "Medium" : "Low",
        requires_approval: requiresApproval,
        target_service: targetSvc || null,
        steps: [{ step: 1, action_code: actionCode, description: `Allowlisted ${actionCode}` }],
        expected_outcome: `Executed allowlisted action ${actionCode}`,
      }),
    onSuccess: () => {
      setTitle("");
      invalidate();
    },
    onError: (e: Error) => setError(e.message),
  });

  const execMut = useMutation({
    mutationFn: (key: string) => api.executeRunbook(key, selectedIncident || undefined),
    onSuccess: invalidate,
    onError: (e: Error) => setError(e.message),
  });

  const approveMut = useMutation({
    mutationFn: (execKey: string) => api.approveRunbookExecution(execKey),
    onSuccess: invalidate,
    onError: (e: Error) => setError(e.message),
  });

  const handleCreate = (e: FormEvent) => {
    e.preventDefault();
    if (!title.trim()) return;
    createMut.mutate();
  };

  const allowlisted = Object.entries(actionsQuery.data?.allowlisted_actions ?? {});

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-3xl font-bold tracking-tight">Knowledge Base &amp; Safe Runbooks</h1>
          <p className="mt-0.5 text-base" style={{ color: "var(--pt-text-muted)" }}>
            Versioned SOPs restricted to predefined allowlisted local-sandbox recovery actions with approval gates.
          </p>
        </div>
        <select
          value={selectedIncident}
          onChange={(e) => setSelectedIncident(e.target.value)}
          className="rounded border px-3 py-1.5 text-sm"
          style={{ backgroundColor: "var(--pt-surface)", borderColor: "var(--pt-border)" }}
        >
          <option value="">Optional Incident Context...</option>
          {(incidentsQuery.data ?? []).map((i) => (
            <option key={i.incident_key} value={i.incident_key}>
              {i.incident_key} · {i.affected_service}
            </option>
          ))}
        </select>
      </div>

      {error ? <ErrorBanner message={error} /> : null}

      <div className="grid gap-5 xl:grid-cols-12">
        <div className="space-y-5 xl:col-span-8">
          <Panel title="Versioned Runbook Library" subtitle="Arbitrary shell/SQL commands are strictly rejected">
            <div className="space-y-3">
              {(runbooksQuery.data?.runbooks ?? []).map((r) => (
                <div
                  key={r.runbook_key}
                  className="rounded border p-4 text-sm"
                  style={{ backgroundColor: "var(--pt-bg)", borderColor: "var(--pt-border)" }}
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <span className="font-mono text-base font-bold">{r.runbook_key}</span>
                      <span className="rounded bg-slate-500/15 px-2 py-0.5 font-mono text-xs">
                        v{r.version}
                      </span>
                      <StatusBadge status={r.risk_level} />
                      {r.requires_approval ? (
                        <span className="rounded bg-amber-500/15 px-2 py-0.5 text-xs font-medium text-amber-400">
                          Approval Required
                        </span>
                      ) : null}
                    </div>
                    <button
                      type="button"
                      onClick={() => execMut.mutate(r.runbook_key)}
                      className="rounded bg-sky-600 px-3 py-1 text-xs font-semibold text-white hover:bg-sky-700"
                    >
                      Execute Runbook
                    </button>
                  </div>
                  <div className="mt-1.5 text-base font-semibold">{r.title}</div>
                  <div className="mt-1 font-mono text-xs" style={{ color: "var(--pt-text-muted)" }}>
                    Target: {r.target_service ?? "global"} · Steps:{" "}
                    {r.steps.map((s) => String(s.action_code)).join(" → ")}
                  </div>
                </div>
              ))}
            </div>
          </Panel>

          <Panel title="Runbook Execution Log" subtitle="Pending approvals and audited allowlisted outputs">
            <div className="space-y-2.5 text-sm">
              {(runbooksQuery.data?.executions ?? []).map((ex) => (
                <div
                  key={ex.execution_key}
                  className="rounded border p-3"
                  style={{ backgroundColor: "var(--pt-bg)", borderColor: "var(--pt-border)" }}
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <span className="font-mono font-semibold">{ex.execution_key}</span>
                      <span className="font-mono text-xs">({ex.runbook_key})</span>
                      <StatusBadge status={ex.status} />
                      {ex.incident_key ? (
                        <Link
                          to={`/incidents?key=${encodeURIComponent(ex.incident_key)}`}
                          className="font-mono text-xs"
                          style={{ color: "var(--pt-accent)" }}
                        >
                          {ex.incident_key}
                        </Link>
                      ) : null}
                    </div>
                    <div className="flex items-center gap-2">
                      <span className="font-mono text-xs" style={{ color: "var(--pt-text-muted)" }}>
                        {formatTime(ex.executed_at)}
                      </span>
                      {ex.status === "PendingApproval" ? (
                        <button
                          type="button"
                          onClick={() => approveMut.mutate(ex.execution_key)}
                          className="rounded bg-emerald-600 px-2.5 py-1 text-xs font-semibold text-white hover:bg-emerald-700"
                        >
                          Approve &amp; Run
                        </button>
                      ) : null}
                    </div>
                  </div>
                  <div className="mt-1 font-mono text-xs" style={{ color: "var(--pt-text-muted)" }}>
                    Requested: {ex.requested_by} · Approved by: {ex.approved_by ?? "Pending"}
                  </div>
                  {ex.step_results.length > 0 ? (
                    <pre className="mt-2 overflow-x-auto rounded bg-slate-950/50 p-2 font-mono text-xs">
                      {JSON.stringify(ex.step_results, null, 2)}
                    </pre>
                  ) : null}
                </div>
              ))}
            </div>
          </Panel>
        </div>

        <div className="xl:col-span-4">
          <Panel title="Author Allowlisted Runbook" subtitle="Select strictly from approved sandbox actions">
            <form onSubmit={handleCreate} className="space-y-3 text-sm">
              <label className="block">
                <span style={{ color: "var(--pt-text-muted)" }}>Title</span>
                <input
                  type="text"
                  required
                  value={title}
                  onChange={(e) => setTitle(e.target.value)}
                  placeholder="Order Service Diagnostic & Clear"
                  className="mt-1 w-full rounded border px-2.5 py-1.5"
                  style={{ backgroundColor: "var(--pt-bg)", borderColor: "var(--pt-border)" }}
                />
              </label>
              <label className="block">
                <span style={{ color: "var(--pt-text-muted)" }}>Allowlisted Action Step</span>
                <select
                  value={actionCode}
                  onChange={(e) => setActionCode(e.target.value)}
                  className="mt-1 w-full rounded border px-2.5 py-1.5 font-mono text-xs"
                  style={{ backgroundColor: "var(--pt-bg)", borderColor: "var(--pt-border)" }}
                >
                  {allowlisted.map(([k, v]) => (
                    <option key={k} value={k}>
                      {k} — {v.label}
                    </option>
                  ))}
                </select>
              </label>
              <label className="block">
                <span style={{ color: "var(--pt-text-muted)" }}>Target Service</span>
                <select
                  value={targetSvc}
                  onChange={(e) => setTargetSvc(e.target.value)}
                  className="mt-1 w-full rounded border px-2.5 py-1.5"
                  style={{ backgroundColor: "var(--pt-bg)", borderColor: "var(--pt-border)" }}
                >
                  <option value="">Global (all services)</option>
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
              <label className="flex items-center gap-2">
                <input
                  type="checkbox"
                  checked={requiresApproval}
                  onChange={(e) => setRequiresApproval(e.target.checked)}
                />
                <span>Require human approval prior to execution</span>
              </label>
              <button
                type="submit"
                disabled={createMut.isPending}
                className="w-full rounded bg-sky-600 px-3 py-2 font-semibold text-white hover:bg-sky-700"
              >
                Save Runbook Version
              </button>
            </form>
          </Panel>
        </div>
      </div>
    </div>
  );
}
