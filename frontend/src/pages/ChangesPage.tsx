import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { ConfirmDialog } from "../components/ConfirmDialog";
import { useToast } from "../components/Toast";
import { EmptyState, ErrorBanner, PageHeader, Panel, StatusBadge, formatTime } from "../components/ui";
import { api } from "../lib/api";

export function ChangesPage() {
  const qc = useQueryClient();
  const { notify } = useToast();
  const [statusFilter, setStatusFilter] = useState("");
  const [search, setSearch] = useState("");
  const [title, setTitle] = useState("");
  const [category, setCategory] = useState("Normal");
  const [risk, setRisk] = useState("Medium");
  const [targetSvc, setTargetSvc] = useState("payment-service");
  const [implPlan, setImplPlan] = useState("");
  const [rollbackPlan, setRollbackPlan] = useState("");
  const [rollbackKey, setRollbackKey] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const changesQuery = useQuery({
    queryKey: ["changes", statusFilter],
    queryFn: () => api.changes(statusFilter || undefined),
    refetchInterval: 5000,
  });

  const invalidate = () => {
    setError(null);
    qc.invalidateQueries({ queryKey: ["changes"] });
  };

  const createMut = useMutation({
    mutationFn: () =>
      api.createChange({
        title,
        category,
        risk_level: risk,
        target_service: targetSvc,
        implementation_plan: implPlan,
        rollback_plan: rollbackPlan,
      }),
    onSuccess: (res) => {
      setTitle("");
      setImplPlan("");
      setRollbackPlan("");
      notify(`Change request ${res.change_key} created.`);
      invalidate();
    },
    onError: (e: Error) => setError(e.message),
  });

  const approveMut = useMutation({
    mutationFn: (k: string) => api.approveChange(k),
    onSuccess: (_r, k) => {
      notify(`Change ${k} approved.`);
      invalidate();
    },
    onError: (e: Error) => setError(e.message),
  });

  const deployMut = useMutation({
    mutationFn: (k: string) => api.deployChange(k),
    onSuccess: (_r, k) => {
      notify(`Change ${k} marked deployed.`);
      invalidate();
    },
    onError: (e: Error) => setError(e.message),
  });

  const rollbackMut = useMutation({
    mutationFn: (k: string) => api.rollbackChange(k),
    onSuccess: (_r, k) => {
      setRollbackKey(null);
      notify(`Change ${k} rolled back.`, "info");
      invalidate();
    },
    onError: (e: Error) => {
      setRollbackKey(null);
      setError(e.message);
    },
  });

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    if (!title.trim()) return;
    createMut.mutate();
  };

  const rows = (changesQuery.data ?? []).filter((c) => {
    const q = search.trim().toLowerCase();
    if (!q) return true;
    return `${c.change_key} ${c.title} ${c.target_service} ${c.category} ${c.status}`
      .toLowerCase()
      .includes(q);
  });

  return (
    <div className="space-y-5">
      <PageHeader
        title="Change & Release Management"
        subtitle="Track code releases and updates before they go live — useful because outages often start right after a fresh deploy."
        actions={
          <select
            aria-label="Filter change status"
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="pt-select w-auto min-w-[145px]"
          >
            <option value="">All States</option>
            {["Requested", "Approved", "Deployed", "RolledBack"].map((s) => (
              <option key={s} value={s}>
                {s}
              </option>
            ))}
          </select>
        }
      />

      {error ? <ErrorBanner message={error} /> : null}

      <div className="grid gap-5 xl:grid-cols-12">
        <div className="xl:col-span-8">
          <Panel
            title="Change & Deployment Queue"
            subtitle="Changes must be approved by Change Manager or Enterprise Administrator before deployment"
            actions={
              <input
                type="search"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Search changes..."
                aria-label="Search changes"
                className="pt-input w-56"
              />
            }
          >
            {rows.length === 0 ? (
              <EmptyState title="No matching change requests" />
            ) : (
              <div className="space-y-3">
                {rows.map((c) => (
                  <div key={c.change_key} className="pt-subcard p-4 text-[13.5px]">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="font-mono text-[14.5px] font-bold">{c.change_key}</span>
                        <StatusBadge status={c.status} />
                        <span
                          className="rounded px-2 py-0.5 font-mono text-[11.5px] font-medium"
                          style={{ backgroundColor: "var(--pt-neutral-bg)", color: "var(--pt-neutral)" }}
                        >
                          {c.category} · Risk {c.risk_level}
                        </span>
                      </div>
                      <span className="font-mono text-[12px]" style={{ color: "var(--pt-text-muted)" }}>
                        Target: {c.target_service}
                      </span>
                    </div>

                    <div className="mt-1.5 text-[14.5px] font-semibold">{c.title}</div>
                    <div className="mt-1 font-mono text-[12px]" style={{ color: "var(--pt-text-muted)" }}>
                      Owner: {c.owner_email} · Approver: {c.approver_email ?? "Pending"} · Deployed:{" "}
                      {formatTime(c.deployed_at)}
                    </div>
                    {c.implementation_plan ? (
                      <div className="mt-1.5 text-[13px]" style={{ color: "var(--pt-text-secondary)" }}>
                        <strong>Plan:</strong> {c.implementation_plan}
                      </div>
                    ) : null}
                    {c.rollback_plan ? (
                      <div className="mt-0.5 text-[13px]" style={{ color: "var(--pt-text-secondary)" }}>
                        <strong>Rollback:</strong> {c.rollback_plan}
                      </div>
                    ) : null}

                    <div
                      className="mt-3 flex flex-wrap items-center justify-between gap-2 border-t pt-2.5"
                      style={{ borderColor: "var(--pt-border)" }}
                    >
                      <div className="flex flex-wrap gap-1.5">
                        {c.linked_incident_keys.map((ik) => (
                          <Link
                            key={ik}
                            to={`/incidents?key=${encodeURIComponent(ik)}`}
                            className="pt-btn pt-btn-secondary pt-btn-sm font-mono"
                            style={{ color: "var(--pt-accent)" }}
                          >
                            {ik}
                          </Link>
                        ))}
                      </div>
                      <div className="flex flex-wrap gap-2">
                        {c.status === "Requested" ? (
                          <button
                            type="button"
                            onClick={() => approveMut.mutate(c.change_key)}
                            disabled={approveMut.isPending}
                            className="pt-btn pt-btn-warn pt-btn-sm"
                          >
                            Approve Change
                          </button>
                        ) : null}
                        {c.status === "Approved" ? (
                          <button
                            type="button"
                            onClick={() => deployMut.mutate(c.change_key)}
                            disabled={deployMut.isPending}
                            className="pt-btn pt-btn-success pt-btn-sm"
                          >
                            Mark Deployed
                          </button>
                        ) : null}
                        {c.status === "Deployed" ? (
                          <button
                            type="button"
                            onClick={() => setRollbackKey(c.change_key)}
                            className="pt-btn pt-btn-danger-outline pt-btn-sm"
                          >
                            Roll Back
                          </button>
                        ) : null}
                      </div>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </Panel>
        </div>

        <div className="xl:col-span-4">
          <Panel title="Submit Change Request" subtitle="Planned or Emergency release change">
            <form onSubmit={handleSubmit} className="space-y-3">
              <label className="block space-y-1">
                <span className="pt-label">Title</span>
                <input
                  type="text"
                  required
                  value={title}
                  onChange={(e) => setTitle(e.target.value)}
                  placeholder="Release v2.5.0 timeout config..."
                  className="pt-input"
                />
              </label>
              <div className="grid grid-cols-2 gap-2.5">
                <label className="block space-y-1">
                  <span className="pt-label">Category</span>
                  <select
                    value={category}
                    onChange={(e) => setCategory(e.target.value)}
                    className="pt-select"
                  >
                    {["Standard", "Normal", "Emergency"].map((x) => (
                      <option key={x} value={x}>
                        {x}
                      </option>
                    ))}
                  </select>
                </label>
                <label className="block space-y-1">
                  <span className="pt-label">Risk</span>
                  <select
                    value={risk}
                    onChange={(e) => setRisk(e.target.value)}
                    className="pt-select"
                  >
                    {["Low", "Medium", "High", "Critical"].map((x) => (
                      <option key={x} value={x}>
                        {x}
                      </option>
                    ))}
                  </select>
                </label>
              </div>
              <label className="block space-y-1">
                <span className="pt-label">Target Service</span>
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
                <span className="pt-label">Implementation Plan</span>
                <textarea
                  rows={2}
                  value={implPlan}
                  onChange={(e) => setImplPlan(e.target.value)}
                  className="pt-textarea"
                />
              </label>
              <label className="block space-y-1">
                <span className="pt-label">Rollback Plan</span>
                <textarea
                  rows={2}
                  value={rollbackPlan}
                  onChange={(e) => setRollbackPlan(e.target.value)}
                  className="pt-textarea"
                />
              </label>
              <button type="submit" disabled={createMut.isPending} className="pt-btn pt-btn-primary w-full">
                Create Change Request
              </button>
            </form>
          </Panel>
        </div>
      </div>

      <ConfirmDialog
        open={Boolean(rollbackKey)}
        title={`Roll Back Change ${rollbackKey ?? ""}?`}
        description="Marks the deployment as RolledBack and records an audited rollback transition."
        confirmLabel="Confirm Rollback"
        variant="danger"
        busy={rollbackMut.isPending}
        onConfirm={() => rollbackKey && rollbackMut.mutate(rollbackKey)}
        onCancel={() => setRollbackKey(null)}
      />
    </div>
  );
}
