import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { ErrorBanner, Panel, StatusBadge, formatTime } from "../components/ui";
import { api } from "../lib/api";

export function ChangesPage() {
  const qc = useQueryClient();
  const [statusFilter, setStatusFilter] = useState("");
  const [title, setTitle] = useState("");
  const [category, setCategory] = useState("Normal");
  const [risk, setRisk] = useState("Medium");
  const [targetSvc, setTargetSvc] = useState("payment-service");
  const [implPlan, setImplPlan] = useState("");
  const [rollbackPlan, setRollbackPlan] = useState("");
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
    onSuccess: () => {
      setTitle("");
      setImplPlan("");
      setRollbackPlan("");
      invalidate();
    },
    onError: (e: Error) => setError(e.message),
  });

  const approveMut = useMutation({
    mutationFn: (k: string) => api.approveChange(k),
    onSuccess: invalidate,
    onError: (e: Error) => setError(e.message),
  });

  const deployMut = useMutation({
    mutationFn: (k: string) => api.deployChange(k),
    onSuccess: invalidate,
    onError: (e: Error) => setError(e.message),
  });

  const rollbackMut = useMutation({
    mutationFn: (k: string) => api.rollbackChange(k),
    onSuccess: invalidate,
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
          <h1 className="text-3xl font-bold tracking-tight">Change &amp; Release Management</h1>
          <p className="mt-0.5 text-base" style={{ color: "var(--pt-text-muted)" }}>
            RBAC-approved change requests, deployment tracking, rollbacks, and incident hypothesis correlation.
          </p>
        </div>
        <select
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
          className="rounded border px-3 py-1.5 text-sm"
          style={{ backgroundColor: "var(--pt-surface)", borderColor: "var(--pt-border)" }}
        >
          <option value="">All States</option>
          {["Requested", "Approved", "Deployed", "RolledBack"].map((s) => (
            <option key={s} value={s}>
              {s}
            </option>
          ))}
        </select>
      </div>

      {error ? <ErrorBanner message={error} /> : null}

      <div className="grid gap-5 xl:grid-cols-12">
        <div className="xl:col-span-8">
          <Panel
            title="Change & Deployment Queue"
            subtitle="Changes must be approved by Change Manager or Enterprise Administrator before deployment"
          >
            <div className="space-y-3">
              {(changesQuery.data ?? []).map((c) => (
                <div
                  key={c.change_key}
                  className="rounded border p-4 text-sm"
                  style={{ backgroundColor: "var(--pt-bg)", borderColor: "var(--pt-border)" }}
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <span className="font-mono text-base font-bold">{c.change_key}</span>
                      <StatusBadge status={c.status} />
                      <span className="rounded bg-slate-500/15 px-2 py-0.5 font-mono text-xs">
                        {c.category} · Risk {c.risk_level}
                      </span>
                    </div>
                    <span className="font-mono text-xs" style={{ color: "var(--pt-text-muted)" }}>
                      Target: {c.target_service}
                    </span>
                  </div>

                  <div className="mt-1.5 text-base font-semibold">{c.title}</div>
                  <div className="mt-1 font-mono text-xs" style={{ color: "var(--pt-text-muted)" }}>
                    Owner: {c.owner_email} · Approver: {c.approver_email ?? "Pending"} · Deployed:{" "}
                    {formatTime(c.deployed_at)}
                  </div>
                  {c.implementation_plan ? (
                    <div className="mt-1.5" style={{ color: "var(--pt-text-muted)" }}>
                      <strong>Plan:</strong> {c.implementation_plan}
                    </div>
                  ) : null}
                  {c.rollback_plan ? (
                    <div className="mt-0.5" style={{ color: "var(--pt-text-muted)" }}>
                      <strong>Rollback:</strong> {c.rollback_plan}
                    </div>
                  ) : null}

                  <div className="mt-3 flex flex-wrap items-center justify-between gap-2 border-t pt-2.5" style={{ borderColor: "var(--pt-border)" }}>
                    <div className="flex flex-wrap gap-1.5">
                      {c.linked_incident_keys.map((ik) => (
                        <Link
                          key={ik}
                          to={`/incidents?key=${encodeURIComponent(ik)}`}
                          className="rounded border px-2 py-0.5 font-mono text-xs"
                          style={{ borderColor: "var(--pt-border)", color: "var(--pt-accent)" }}
                        >
                          {ik}
                        </Link>
                      ))}
                    </div>
                    <div className="flex gap-2">
                      {c.status === "Requested" ? (
                        <button
                          type="button"
                          onClick={() => approveMut.mutate(c.change_key)}
                          className="rounded bg-amber-600 px-2.5 py-1 text-xs font-semibold text-white hover:bg-amber-700"
                        >
                          Approve Change
                        </button>
                      ) : null}
                      {c.status === "Approved" ? (
                        <button
                          type="button"
                          onClick={() => deployMut.mutate(c.change_key)}
                          className="rounded bg-emerald-600 px-2.5 py-1 text-xs font-semibold text-white hover:bg-emerald-700"
                        >
                          Mark Deployed
                        </button>
                      ) : null}
                      {c.status === "Deployed" ? (
                        <button
                          type="button"
                          onClick={() => rollbackMut.mutate(c.change_key)}
                          className="rounded border border-rose-500/40 bg-rose-500/10 px-2.5 py-1 text-xs font-semibold text-rose-400"
                        >
                          Roll Back
                        </button>
                      ) : null}
                    </div>
                  </div>
                </div>
              ))}
            </div>
          </Panel>
        </div>

        <div className="xl:col-span-4">
          <Panel title="Submit Change Request" subtitle="Planned or Emergency release change">
            <form onSubmit={handleSubmit} className="space-y-3 text-sm">
              <label className="block">
                <span style={{ color: "var(--pt-text-muted)" }}>Title</span>
                <input
                  type="text"
                  required
                  value={title}
                  onChange={(e) => setTitle(e.target.value)}
                  placeholder="Release v2.5.0 timeout config..."
                  className="mt-1 w-full rounded border px-2.5 py-1.5"
                  style={{ backgroundColor: "var(--pt-bg)", borderColor: "var(--pt-border)" }}
                />
              </label>
              <div className="grid grid-cols-2 gap-2">
                <label className="block">
                  <span style={{ color: "var(--pt-text-muted)" }}>Category</span>
                  <select
                    value={category}
                    onChange={(e) => setCategory(e.target.value)}
                    className="mt-1 w-full rounded border px-2.5 py-1.5"
                    style={{ backgroundColor: "var(--pt-bg)", borderColor: "var(--pt-border)" }}
                  >
                    {["Standard", "Normal", "Emergency"].map((x) => (
                      <option key={x} value={x}>
                        {x}
                      </option>
                    ))}
                  </select>
                </label>
                <label className="block">
                  <span style={{ color: "var(--pt-text-muted)" }}>Risk</span>
                  <select
                    value={risk}
                    onChange={(e) => setRisk(e.target.value)}
                    className="mt-1 w-full rounded border px-2.5 py-1.5"
                    style={{ backgroundColor: "var(--pt-bg)", borderColor: "var(--pt-border)" }}
                  >
                    {["Low", "Medium", "High", "Critical"].map((x) => (
                      <option key={x} value={x}>
                        {x}
                      </option>
                    ))}
                  </select>
                </label>
              </div>
              <label className="block">
                <span style={{ color: "var(--pt-text-muted)" }}>Target Service</span>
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
                <span style={{ color: "var(--pt-text-muted)" }}>Implementation Plan</span>
                <textarea
                  rows={2}
                  value={implPlan}
                  onChange={(e) => setImplPlan(e.target.value)}
                  className="mt-1 w-full rounded border px-2.5 py-1.5"
                  style={{ backgroundColor: "var(--pt-bg)", borderColor: "var(--pt-border)" }}
                />
              </label>
              <label className="block">
                <span style={{ color: "var(--pt-text-muted)" }}>Rollback Plan</span>
                <textarea
                  rows={2}
                  value={rollbackPlan}
                  onChange={(e) => setRollbackPlan(e.target.value)}
                  className="mt-1 w-full rounded border px-2.5 py-1.5"
                  style={{ backgroundColor: "var(--pt-bg)", borderColor: "var(--pt-border)" }}
                />
              </label>
              <button
                type="submit"
                disabled={createMut.isPending}
                className="w-full rounded bg-sky-600 px-3 py-2 font-semibold text-white hover:bg-sky-700"
              >
                Create Change Request
              </button>
            </form>
          </Panel>
        </div>
      </div>
    </div>
  );
}
