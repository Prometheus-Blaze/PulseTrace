import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { DataTable, type DataTableColumn } from "../components/DataTable";
import { useToast } from "../components/Toast";
import { ErrorBanner, PageHeader, Panel, StatusBadge, formatTime } from "../components/ui";
import { api, type RunbookDocItem, type RunbookExecItem } from "../lib/api";

export function RunbooksPage() {
  const qc = useQueryClient();
  const { notify } = useToast();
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
    onSuccess: (res) => {
      setTitle("");
      notify(`Runbook ${res.runbook_key} saved.`);
      invalidate();
    },
    onError: (e: Error) => setError(e.message),
  });

  const execMut = useMutation({
    mutationFn: (key: string) => api.executeRunbook(key, selectedIncident || undefined),
    onSuccess: (res) => {
      notify(`Runbook execution ${res.execution_key} queued (${res.status}).`, "info");
      invalidate();
    },
    onError: (e: Error) => setError(e.message),
  });

  const approveMut = useMutation({
    mutationFn: (execKey: string) => api.approveRunbookExecution(execKey),
    onSuccess: (_r, execKey) => {
      notify(`Runbook execution ${execKey} approved and executed.`);
      invalidate();
    },
    onError: (e: Error) => setError(e.message),
  });

  const handleCreate = (e: FormEvent) => {
    e.preventDefault();
    if (!title.trim()) return;
    createMut.mutate();
  };

  const allowlisted = Object.entries(actionsQuery.data?.allowlisted_actions ?? {});

  const runbookCols: DataTableColumn<RunbookDocItem>[] = [
    {
      key: "runbook_key",
      header: "Runbook",
      minWidth: 135,
      sortValue: (r) => r.runbook_key,
      render: (r) => (
        <div className="flex flex-wrap items-center gap-1.5">
          <span className="font-mono font-bold">{r.runbook_key}</span>
          <span
            className="rounded px-1.5 py-0.5 font-mono text-[11px]"
            style={{ backgroundColor: "var(--pt-neutral-bg)", color: "var(--pt-neutral)" }}
          >
            v{r.version}
          </span>
        </div>
      ),
    },
    {
      key: "title",
      header: "Title & Steps",
      minWidth: 260,
      sortValue: (r) => r.title,
      render: (r) => (
        <div>
          <div className="font-semibold">{r.title}</div>
          <div className="font-mono text-[11.5px]" style={{ color: "var(--pt-text-muted)" }}>
            Target: {r.target_service ?? "global"} · {r.steps.map((s: Record<string, unknown>) => String(s.action_code)).join(" → ")}
          </div>
        </div>
      ),
    },
    {
      key: "risk",
      header: "Risk & Gate",
      minWidth: 155,
      sortValue: (r) => r.risk_level,
      render: (r) => (
        <div className="flex flex-wrap items-center gap-1.5">
          <StatusBadge status={r.risk_level} />
          {r.requires_approval ? (
            <span
              className="rounded border px-1.5 py-0.5 text-[11px] font-semibold"
              style={{
                backgroundColor: "var(--pt-warn-bg)",
                color: "var(--pt-warn)",
                borderColor: "var(--pt-warn-border)",
              }}
            >
              Gated
            </span>
          ) : null}
        </div>
      ),
    },
    {
      key: "action",
      header: "Action",
      align: "right",
      minWidth: 150,
      render: (r) => (
        <button
          type="button"
          onClick={() => execMut.mutate(r.runbook_key)}
          disabled={execMut.isPending}
          className="pt-btn pt-btn-primary pt-btn-sm"
        >
          Execute Runbook
        </button>
      ),
    },
  ];

  const execCols: DataTableColumn<RunbookExecItem>[] = [
    {
      key: "execution_key",
      header: "Execution ID",
      minWidth: 165,
      sortValue: (ex) => ex.execution_key,
      render: (ex) => (
        <div>
          <span className="font-mono font-bold">{ex.execution_key}</span>
          <span className="ml-1.5 font-mono text-[11.5px]" style={{ color: "var(--pt-text-muted)" }}>
            ({ex.runbook_key})
          </span>
        </div>
      ),
    },
    {
      key: "status",
      header: "Status",
      minWidth: 145,
      sortValue: (ex) => ex.status,
      render: (ex) => <StatusBadge status={ex.status} />,
    },
    {
      key: "incident",
      header: "Incident",
      minWidth: 110,
      render: (ex) =>
        ex.incident_key ? (
          <Link
            to={`/incidents?key=${encodeURIComponent(ex.incident_key)}`}
            className="font-mono font-semibold hover:underline"
            style={{ color: "var(--pt-accent)" }}
          >
            {ex.incident_key}
          </Link>
        ) : (
          <span style={{ color: "var(--pt-text-muted)" }}>—</span>
        ),
    },
    {
      key: "audit",
      header: "Requested / Approved",
      minWidth: 210,
      render: (ex) => (
        <div className="font-mono text-[11.5px]" style={{ color: "var(--pt-text-secondary)" }}>
          <div>Req: {ex.requested_by}</div>
          <div>App: {ex.approved_by ?? "Pending"}</div>
        </div>
      ),
    },
    {
      key: "executed_at",
      header: "Timestamp",
      minWidth: 155,
      render: (ex) => (
        <span className="font-mono text-[12px]" style={{ color: "var(--pt-text-muted)" }}>
          {formatTime(ex.executed_at)}
        </span>
      ),
    },
    {
      key: "action",
      header: "Action",
      align: "right",
      minWidth: 145,
      render: (ex) =>
        ex.status === "PendingApproval" ? (
          <button
            type="button"
            onClick={() => approveMut.mutate(ex.execution_key)}
            disabled={approveMut.isPending}
            className="pt-btn pt-btn-success pt-btn-sm"
          >
            Approve &amp; Run
          </button>
        ) : (
          <span className="text-[12px]" style={{ color: "var(--pt-text-muted)" }}>
            Completed
          </span>
        ),
    },
  ];

  return (
    <div className="space-y-5">
      <PageHeader
        title="Knowledge Base & Safe Runbooks"
        subtitle="Step-by-step fix guides restricted to safe pre-approved actions (random shell or SQL commands are blocked)."
        actions={
          <select
            aria-label="Optional incident context"
            value={selectedIncident}
            onChange={(e) => setSelectedIncident(e.target.value)}
            className="pt-select w-auto min-w-[230px]"
          >
            <option value="">Optional Incident Context...</option>
            {(incidentsQuery.data ?? []).map((i) => (
              <option key={i.incident_key} value={i.incident_key}>
                {i.incident_key} · {i.affected_service}
              </option>
            ))}
          </select>
        }
      />

      {error ? <ErrorBanner message={error} /> : null}

      <div className="grid gap-5 xl:grid-cols-12">
        <div className="space-y-5 xl:col-span-8">
          <Panel
            title="Versioned Runbook Library"
            subtitle="Only safe pre-approved actions can run — random shell/SQL commands are blocked"
          >
            <DataTable
              data={runbooksQuery.data?.runbooks ?? []}
              columns={runbookCols}
              rowKey={(r) => r.runbook_key}
              searchPlaceholder="Search runbooks..."
              searchText={(r) => `${r.runbook_key} ${r.title} ${r.target_service ?? ""}`}
              pageSize={10}
              emptyTitle="No runbooks registered"
              ariaLabel="Versioned Runbook Library"
            />
          </Panel>

          <Panel
            title="Runbook Execution Log"
            subtitle="Pending approvals and audited allowlisted outputs"
          >
            <DataTable
              data={runbooksQuery.data?.executions ?? []}
              columns={execCols}
              rowKey={(ex) => ex.execution_key}
              searchPlaceholder="Search executions..."
              searchText={(ex) => `${ex.execution_key} ${ex.runbook_key} ${ex.status} ${ex.requested_by}`}
              pageSize={10}
              emptyTitle="No runbook executions recorded yet"
              ariaLabel="Runbook Execution Log"
            />
          </Panel>
        </div>

        <div className="xl:col-span-4">
          <Panel
            title="Author Allowlisted Runbook"
            subtitle="Select strictly from approved sandbox actions"
          >
            <form onSubmit={handleCreate} className="space-y-3">
              <label className="block space-y-1">
                <span className="pt-label">Title</span>
                <input
                  type="text"
                  required
                  value={title}
                  onChange={(e) => setTitle(e.target.value)}
                  placeholder="Order Service Diagnostic & Clear"
                  className="pt-input"
                />
              </label>
              <label className="block space-y-1">
                <span className="pt-label">Allowlisted Action Step</span>
                <select
                  value={actionCode}
                  onChange={(e) => setActionCode(e.target.value)}
                  className="pt-select font-mono text-[12.5px]"
                >
                  {allowlisted.map(([k, v]) => (
                    <option key={k} value={k}>
                      {k} — {v.label}
                    </option>
                  ))}
                </select>
              </label>
              <label className="block space-y-1">
                <span className="pt-label">Target Service</span>
                <select
                  value={targetSvc}
                  onChange={(e) => setTargetSvc(e.target.value)}
                  className="pt-select font-mono"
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
              <label className="flex cursor-pointer items-center gap-2 text-[13px]">
                <input
                  type="checkbox"
                  checked={requiresApproval}
                  onChange={(e) => setRequiresApproval(e.target.checked)}
                />
                <span>Require human approval prior to execution</span>
              </label>
              <button type="submit" disabled={createMut.isPending} className="pt-btn pt-btn-primary w-full">
                Save Runbook Version
              </button>
            </form>
          </Panel>
        </div>
      </div>
    </div>
  );
}
