import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, FlaskConical, Pause, Play, RotateCcw, ShieldAlert, Square } from "lucide-react";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { ErrorBanner, Panel, StatusBadge, formatTime } from "../components/ui";
import { api } from "../lib/api";

export function SimulationLabPage() {
  const qc = useQueryClient();

  const [ordersPerMin, setOrdersPerMin] = useState(24);
  const [concurrency, setConcurrency] = useState(2);
  const [durationSec, setDurationSec] = useState(120);
  const [seed, setSeed] = useState(42);
  const [failureProb, setFailureProb] = useState(0);

  const [targetService, setTargetService] = useState("payment-service");
  const [faultType, setFaultType] = useState("db_operation_delay");
  const [intensity, setIntensity] = useState(550);
  const [ttlSeconds, setTtlSeconds] = useState(180);

  const [activeExpId, setActiveExpId] = useState<string | null>(null);
  const [expIncidentKey, setExpIncidentKey] = useState<string | null>(null);
  const [evalReport, setEvalReport] = useState<Record<string, unknown> | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);

  const [scCategory, setScCategory] = useState("");
  const [scExecOnly, setScExecOnly] = useState(false);
  const [scSearch, setScSearch] = useState("");

  const scenariosQuery = useQuery({
    queryKey: ["scenarios-cat", scCategory, scExecOnly, scSearch],
    queryFn: () =>
      api.scenarios({
        category: scCategory || undefined,
        execution_status: scExecOnly ? "EXECUTABLE" : undefined,
        search: scSearch || undefined,
      }),
  });

  const simQuery = useQuery({
    queryKey: ["sim-status"],
    queryFn: api.simulationStatus,
    refetchInterval: 2000,
  });
  const catalogQuery = useQuery({ queryKey: ["fault-catalog"], queryFn: api.faultCatalog });
  const faultsQuery = useQuery({
    queryKey: ["faults"],
    queryFn: () => api.faults(false),
    refetchInterval: 2500,
  });
  const expQuery = useQuery({
    queryKey: ["experiments"],
    queryFn: api.experiments,
    refetchInterval: 4000,
  });
  const incidentsQuery = useQuery({
    queryKey: ["incidents"],
    queryFn: () => api.incidents(),
    refetchInterval: 4000,
  });

  const runningExp = (expQuery.data ?? []).find((e) => e.status === "RUNNING");
  const latestExp = runningExp ?? expQuery.data?.[0] ?? null;
  const targetSvcHint = runningExp?.injected_service ?? "payment-service";
  const openIncident =
    (incidentsQuery.data ?? []).find(
      (i) => !["Resolved", "Closed"].includes(i.status) && i.affected_service === targetSvcHint
    ) ??
    (incidentsQuery.data ?? []).find((i) => !["Resolved", "Closed"].includes(i.status));
  const resolvedExpId = activeExpId ?? runningExp?.experiment_id ?? latestExp?.experiment_id ?? null;
  const resolvedIncidentKey =
    expIncidentKey ?? openIncident?.incident_key ?? latestExp?.incident_key ?? null;

  const invalidateAll = () => {
    qc.invalidateQueries({ queryKey: ["sim-status"] });
    qc.invalidateQueries({ queryKey: ["faults"] });
    qc.invalidateQueries({ queryKey: ["experiments"] });
    qc.invalidateQueries({ queryKey: ["incidents"] });
    qc.invalidateQueries({ queryKey: ["alerts"] });
  };

  const startMut = useMutation({
    mutationFn: () =>
      api.simulationStart({
        name: "Northstar O2C Interactive Workload",
        process_code: "ORDER_TO_CASH",
        orders_per_minute: ordersPerMin,
        concurrency,
        duration_seconds: durationSec,
        random_seed: seed,
        failure_probability: failureProb,
      }),
    onSuccess: () => {
      setActionError(null);
      invalidateAll();
    },
    onError: (e: Error) => setActionError(e.message),
  });

  const pauseMut = useMutation({
    mutationFn: api.simulationPause,
    onSuccess: invalidateAll,
    onError: (e: Error) => setActionError(e.message),
  });
  const execScenarioMut = useMutation({
    mutationFn: (scenarioId: string) => api.executeScenario(scenarioId, { ttl_seconds: 150 }),
    onSuccess: (res) => {
      setActionError(null);
      setActiveExpId(res.experiment_id);
      invalidateAll();
    },
    onError: (e: Error) => setActionError(e.message),
  });
  const resumeMut = useMutation({
    mutationFn: api.simulationResume,
    onSuccess: invalidateAll,
    onError: (e: Error) => setActionError(e.message),
  });
  const stopMut = useMutation({
    mutationFn: api.simulationStop,
    onSuccess: invalidateAll,
    onError: (e: Error) => setActionError(e.message),
  });
  const resetMut = useMutation({
    mutationFn: api.simulationReset,
    onSuccess: invalidateAll,
    onError: (e: Error) => setActionError(e.message),
  });

  const injectMut = useMutation({
    mutationFn: () =>
      api.injectFault({
        target_service: targetService,
        fault_type: faultType,
        intensity,
        ttl_seconds: ttlSeconds,
      }),
    onSuccess: () => {
      setActionError(null);
      invalidateAll();
    },
    onError: (e: Error) => setActionError(e.message),
  });

  const deactivateMut = useMutation({
    mutationFn: (faultId: string) => api.deactivateFault(faultId),
    onSuccess: invalidateAll,
    onError: (e: Error) => setActionError(e.message),
  });

  const resetFaultsMut = useMutation({
    mutationFn: api.resetAllFaults,
    onSuccess: invalidateAll,
    onError: (e: Error) => setActionError(e.message),
  });

  const startExpMut = useMutation({
    mutationFn: () =>
      api.startExperimentWithFault({
        scenario_code: "PAYMENT_DATABASE_DEGRADATION",
        target_service: "payment-service",
        fault_type: "db_operation_delay",
        intensity: 550,
        ttl_seconds: 180,
      }),
    onSuccess: (res) => {
      setActiveExpId(res.experiment_id);
      setEvalReport(null);
      setActionError(null);
      invalidateAll();
    },
    onError: (e: Error) => setActionError(e.message),
  });

  const detectMut = useMutation({
    mutationFn: () => api.runDetection(1),
    onSuccess: (res) => {
      const targetAlert = (res.alerts ?? []).find(
        (a) => a.source_service === targetSvcHint && a.incident_key
      );
      if (targetAlert?.incident_key) {
        setExpIncidentKey(targetAlert.incident_key);
      } else {
        setExpIncidentKey(null);
      }
      invalidateAll();
    },
    onError: (e: Error) => setActionError(e.message),
  });

  const recoverExpMut = useMutation({
    mutationFn: async () => {
      if (!resolvedExpId) throw new Error("Start an experiment first.");
      return api.recoverExperiment(resolvedExpId, resolvedIncidentKey ?? undefined);
    },
    onSuccess: () => {
      setActionError(null);
      invalidateAll();
    },
    onError: (e: Error) => setActionError(e.message),
  });

  const evaluateExpMut = useMutation({
    mutationFn: async () => {
      if (!resolvedExpId) throw new Error("Start an experiment first.");
      return api.evaluateExperiment(resolvedExpId, resolvedIncidentKey ?? undefined);
    },
    onSuccess: (rep) => {
      setActionError(null);
      setEvalReport(rep);
      invalidateAll();
    },
    onError: (e: Error) => setActionError(e.message),
  });

  const activeRun = simQuery.data?.active_run;
  const activeFaults = (faultsQuery.data ?? []).filter((f) => f.active);
  const faultCatalog = catalogQuery.data;

  useEffect(() => {
    if (activeRun && ["RUNNING", "PAUSED"].includes(activeRun.status)) {
      setOrdersPerMin(activeRun.orders_per_minute);
      setConcurrency(activeRun.concurrency);
    }
  }, [activeRun?.run_key]);

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <div>
          <h1 className="text-3xl font-bold font-semibold tracking-tight">Simulation &amp; Fault Laboratory</h1>
          <p className="mt-0.5 text-base" style={{ color: "var(--pt-text-muted)" }}>
            Drive real Order-to-Cash traffic, inject bounded sandbox faults, and evaluate isolated ground-truth RCA.
          </p>
        </div>
        {faultCatalog ? (
          <div className="flex items-center gap-2 text-sm">
            <span style={{ color: "var(--pt-text-muted)" }}>Sandbox Guard:</span>
            <StatusBadge status={faultCatalog.sandbox_enabled ? "OPERATIONAL" : "ERROR"} />
          </div>
        ) : null}
      </div>

      {actionError ? <ErrorBanner message={actionError} /> : null}

      {activeFaults.length > 0 ? (
        <div
          className="flex flex-wrap items-center justify-between gap-3 rounded-md border px-4 py-2.5 text-sm"
          style={{
            backgroundColor: "var(--pt-err-bg)",
            borderColor: "var(--pt-err)",
            color: "var(--pt-err)",
          }}
        >
          <div className="flex items-center gap-2 font-medium">
            <AlertTriangle size={15} />
            <span>
              {activeFaults.length} active fault(s):{" "}
              {activeFaults.map((f) => `${f.target_service} (${f.fault_type})`).join(", ")}
            </span>
          </div>
          <button
            type="button"
            onClick={() => resetFaultsMut.mutate()}
            className="rounded bg-red-600 px-2.5 py-1 text-xs font-semibold text-white hover:bg-red-700"
          >
            Emergency Reset All Faults
          </button>
        </div>
      ) : null}

      <div className="grid gap-5 lg:grid-cols-2">
        <Panel
          title="Simulation Control Centre"
          subtitle="Bounded background traffic generator targeting Northstar API Gateway"
          actions={activeRun ? <StatusBadge status={activeRun.status} /> : null}
        >
          <div className="grid grid-cols-2 gap-3 text-sm sm:grid-cols-3">
            <label className="space-y-1">
              <span className="block font-medium" style={{ color: "var(--pt-text-muted)" }}>
                Orders / Min (1–120)
              </span>
              <input
                type="number"
                min={1}
                max={120}
                value={ordersPerMin}
                onChange={(e) => setOrdersPerMin(Number(e.target.value))}
                className="w-full rounded border px-2.5 py-1.5 font-mono text-sm"
                style={{ backgroundColor: "var(--pt-bg)", borderColor: "var(--pt-border)" }}
              />
            </label>
            <label className="space-y-1">
              <span className="block font-medium" style={{ color: "var(--pt-text-muted)" }}>
                Concurrency (1–4)
              </span>
              <input
                type="number"
                min={1}
                max={4}
                value={concurrency}
                onChange={(e) => setConcurrency(Number(e.target.value))}
                className="w-full rounded border px-2.5 py-1.5 font-mono text-sm"
                style={{ backgroundColor: "var(--pt-bg)", borderColor: "var(--pt-border)" }}
              />
            </label>
            <label className="space-y-1">
              <span className="block font-medium" style={{ color: "var(--pt-text-muted)" }}>
                Duration (sec)
              </span>
              <input
                type="number"
                min={10}
                max={1800}
                value={durationSec}
                onChange={(e) => setDurationSec(Number(e.target.value))}
                className="w-full rounded border px-2.5 py-1.5 font-mono text-sm"
                style={{ backgroundColor: "var(--pt-bg)", borderColor: "var(--pt-border)" }}
              />
            </label>
            <label className="space-y-1">
              <span className="block font-medium" style={{ color: "var(--pt-text-muted)" }}>
                Random Seed
              </span>
              <input
                type="number"
                value={seed}
                onChange={(e) => setSeed(Number(e.target.value))}
                className="w-full rounded border px-2.5 py-1.5 font-mono text-sm"
                style={{ backgroundColor: "var(--pt-bg)", borderColor: "var(--pt-border)" }}
              />
            </label>
            <label className="space-y-1">
              <span className="block font-medium" style={{ color: "var(--pt-text-muted)" }}>
                Failure Prob (0–1)
              </span>
              <input
                type="number"
                min={0}
                max={1}
                step={0.05}
                value={failureProb}
                onChange={(e) => setFailureProb(Number(e.target.value))}
                className="w-full rounded border px-2.5 py-1.5 font-mono text-sm"
                style={{ backgroundColor: "var(--pt-bg)", borderColor: "var(--pt-border)" }}
              />
            </label>
          </div>

          <div className="mt-4 flex flex-wrap gap-2">
            <button
              type="button"
              onClick={() => startMut.mutate()}
              disabled={startMut.isPending}
              className="inline-flex items-center gap-1.5 rounded bg-sky-600 px-3 py-1.5 text-sm font-medium text-white hover:bg-sky-700 disabled:opacity-50"
            >
              <Play size={13} /> Start Simulation
            </button>
            <button
              type="button"
              onClick={() => pauseMut.mutate()}
              disabled={!activeRun || activeRun.status !== "RUNNING"}
              className="inline-flex items-center gap-1.5 rounded border px-3 py-1.5 text-sm font-medium disabled:opacity-40"
              style={{ borderColor: "var(--pt-border)" }}
            >
              <Pause size={13} /> Pause
            </button>
            <button
              type="button"
              onClick={() => resumeMut.mutate()}
              disabled={!activeRun || activeRun.status !== "PAUSED"}
              className="inline-flex items-center gap-1.5 rounded border px-3 py-1.5 text-sm font-medium disabled:opacity-40"
              style={{ borderColor: "var(--pt-border)" }}
            >
              <Play size={13} /> Resume
            </button>
            <button
              type="button"
              onClick={() => stopMut.mutate()}
              disabled={!activeRun || !["RUNNING", "PAUSED"].includes(activeRun.status)}
              className="inline-flex items-center gap-1.5 rounded border px-3 py-1.5 text-sm font-medium disabled:opacity-40"
              style={{ borderColor: "var(--pt-border)" }}
            >
              <Square size={13} /> Stop
            </button>
            <button
              type="button"
              onClick={() => resetMut.mutate()}
              className="inline-flex items-center gap-1.5 rounded border px-3 py-1.5 text-sm font-medium"
              style={{ borderColor: "var(--pt-border)" }}
            >
              <RotateCcw size={13} /> Reset All
            </button>
          </div>

          {activeRun ? (
            <div
              className="mt-4 grid grid-cols-4 gap-2 rounded border p-3 text-sm"
              style={{ backgroundColor: "var(--pt-bg)", borderColor: "var(--pt-border)" }}
            >
              <div>
                <div className="text-sm uppercase" style={{ color: "var(--pt-text-muted)" }}>
                  Generated
                </div>
                <div className="font-mono text-lg font-semibold">
                  {activeRun.stats.generated ?? 0}
                </div>
              </div>
              <div>
                <div className="text-sm uppercase" style={{ color: "var(--pt-text-muted)" }}>
                  Succeeded
                </div>
                <div className="font-mono text-lg font-semibold text-emerald-500">
                  {activeRun.stats.succeeded ?? 0}
                </div>
              </div>
              <div>
                <div className="text-sm uppercase" style={{ color: "var(--pt-text-muted)" }}>
                  Failed
                </div>
                <div className="font-mono text-lg font-semibold text-rose-500">
                  {activeRun.stats.failed ?? 0}
                </div>
              </div>
              <div>
                <div className="text-sm uppercase" style={{ color: "var(--pt-text-muted)" }}>
                  Avg Latency
                </div>
                <div className="whitespace-nowrap font-mono text-lg font-semibold">
                  {activeRun.stats.avg_latency_ms ?? 0} ms
                </div>
              </div>
              {activeRun.stats.last_error ? (
                <div className="col-span-4 truncate font-mono text-xs text-rose-400">
                  Last error: {activeRun.stats.last_error}
                </div>
              ) : null}
            </div>
          ) : null}
        </Panel>

        <Panel
          title="Real Fault Injection Control"
          subtitle="Sandbox-isolated runtime hooks with mandatory TTL auto-expiry"
        >
          <div className="grid grid-cols-2 gap-3 text-sm">
            <label className="space-y-1">
              <span className="block font-medium" style={{ color: "var(--pt-text-muted)" }}>
                Target Service
              </span>
              <select
                value={targetService}
                onChange={(e) => setTargetService(e.target.value)}
                className="w-full rounded border px-2.5 py-1.5 text-sm"
                style={{ backgroundColor: "var(--pt-bg)", borderColor: "var(--pt-border)" }}
              >
                {(faultCatalog?.supported_services ?? ["payment-service"]).map((svc) => (
                  <option key={svc} value={svc}>
                    {svc}
                  </option>
                ))}
              </select>
            </label>
            <label className="space-y-1">
              <span className="block font-medium" style={{ color: "var(--pt-text-muted)" }}>
                Fault Mechanism
              </span>
              <select
                value={faultType}
                onChange={(e) => {
                  const ft = e.target.value;
                  setFaultType(ft);
                  const found = faultCatalog?.fault_types.find((f) => f.fault_type === ft);
                  if (found) setIntensity(found.default_intensity);
                }}
                className="w-full rounded border px-2.5 py-1.5 text-sm"
                style={{ backgroundColor: "var(--pt-bg)", borderColor: "var(--pt-border)" }}
              >
                {(faultCatalog?.fault_types ?? []).map((ft) => (
                  <option key={ft.fault_type} value={ft.fault_type}>
                    {ft.label}
                  </option>
                ))}
              </select>
            </label>
            <label className="space-y-1">
              <span className="block font-medium" style={{ color: "var(--pt-text-muted)" }}>
                Intensity (ms or prob)
              </span>
              <input
                type="number"
                step="any"
                value={intensity}
                onChange={(e) => setIntensity(Number(e.target.value))}
                className="w-full rounded border px-2.5 py-1.5 font-mono text-sm"
                style={{ backgroundColor: "var(--pt-bg)", borderColor: "var(--pt-border)" }}
              />
            </label>
            <label className="space-y-1">
              <span className="block font-medium" style={{ color: "var(--pt-text-muted)" }}>
                Auto-Expiry TTL (sec)
              </span>
              <input
                type="number"
                min={5}
                max={900}
                value={ttlSeconds}
                onChange={(e) => setTtlSeconds(Number(e.target.value))}
                className="w-full rounded border px-2.5 py-1.5 font-mono text-sm"
                style={{ backgroundColor: "var(--pt-bg)", borderColor: "var(--pt-border)" }}
              />
            </label>
          </div>

          <div className="mt-4 flex flex-wrap gap-2">
            <button
              type="button"
              onClick={() => injectMut.mutate()}
              disabled={injectMut.isPending}
              className="inline-flex items-center gap-1.5 rounded bg-amber-600 px-3 py-1.5 text-sm font-medium text-white hover:bg-amber-700 disabled:opacity-50"
            >
              <ShieldAlert size={13} /> Inject Fault
            </button>
            <button
              type="button"
              onClick={() => resetFaultsMut.mutate()}
              className="inline-flex items-center gap-1.5 rounded border px-3 py-1.5 text-sm font-medium"
              style={{ borderColor: "var(--pt-border)" }}
            >
              <RotateCcw size={13} /> Clear Active Faults
            </button>
          </div>

          <div className="mt-4 max-h-44 overflow-y-auto">
            <table className="w-full text-left text-sm">
              <thead>
                <tr className="border-b" style={{ borderColor: "var(--pt-border)", color: "var(--pt-text-muted)" }}>
                  <th className="py-1.5 pr-2">Target</th>
                  <th className="py-1.5 pr-2">Fault</th>
                  <th className="py-1.5 pr-2">Status</th>
                  <th className="py-1.5 text-right">Action</th>
                </tr>
              </thead>
              <tbody>
                {(faultsQuery.data ?? []).slice(0, 8).map((f) => (
                  <tr key={f.fault_id} className="border-b last:border-b-0" style={{ borderColor: "var(--pt-border)" }}>
                    <td className="py-1.5 pr-2 font-mono">{f.target_service}</td>
                    <td className="py-1.5 pr-2">
                      {f.fault_type} ({f.intensity})
                    </td>
                    <td className="py-1.5 pr-2">
                      <StatusBadge status={f.active ? "ERROR" : f.auto_rolled_back ? "COMPENSATED" : "OK"} />
                    </td>
                    <td className="py-1.5 text-right">
                      {f.active ? (
                        <button
                          type="button"
                          onClick={() => deactivateMut.mutate(f.fault_id)}
                          className="text-xs font-medium text-sky-400 hover:underline"
                        >
                          Deactivate
                        </button>
                      ) : (
                        <span className="text-xs" style={{ color: "var(--pt-text-muted)" }}>
                          {formatTime(f.expires_at)}
                        </span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Panel>
      </div>

      <Panel
        title="Guided Experiment: Payment Database Degradation"
        subtitle="End-to-end ground-truth isolated scenario (ADR-005): baseline → DB delay → detect → RCA → recover → evaluate"
        actions={
          <span className="inline-flex items-center gap-1 text-sm font-mono" style={{ color: "var(--pt-text-muted)" }}>
            <FlaskConical size={16} /> {resolvedExpId ?? "Ready"}
          </span>
        }
      >
        <div className="flex flex-wrap items-center gap-2.5">
          <button
            type="button"
            onClick={() => startExpMut.mutate()}
            className="rounded bg-sky-600 px-3 py-1.5 text-sm font-medium text-white hover:bg-sky-700"
          >
            1. Capture Baseline &amp; Inject Payment DB Delay
          </button>
          <button
            type="button"
            onClick={() => detectMut.mutate()}
            className="rounded border px-3 py-1.5 text-sm font-medium"
            style={{ borderColor: "var(--pt-border)" }}
          >
            2. Run Anomaly Detection &amp; Open Incident
          </button>
          <button
            type="button"
            onClick={() => recoverExpMut.mutate()}
            disabled={!resolvedExpId}
            className="rounded border px-3 py-1.5 text-sm font-medium disabled:opacity-40"
            style={{ borderColor: "var(--pt-border)" }}
          >
            3. Deactivate Fault
          </button>
          <button
            type="button"
            onClick={() => evaluateExpMut.mutate()}
            disabled={!resolvedExpId}
            className="rounded bg-emerald-600 px-3 py-1.5 text-sm font-medium text-white hover:bg-emerald-700 disabled:opacity-40"
          >
            4. Verify Recovery &amp; Evaluate
          </button>
          {resolvedIncidentKey ? (
            <Link
              to={`/incidents?key=${encodeURIComponent(resolvedIncidentKey)}`}
              className="text-sm font-medium"
              style={{ color: "var(--pt-accent)" }}
            >
              Inspect {resolvedIncidentKey} →
            </Link>
          ) : null}
        </div>

        {evalReport ? (
          <div
            className="mt-4 grid gap-3 rounded border p-3 text-sm sm:grid-cols-3 lg:grid-cols-6"
            style={{ backgroundColor: "var(--pt-bg)", borderColor: "var(--pt-border)" }}
          >
            <div>
              <div style={{ color: "var(--pt-text-muted)" }}>Verdict</div>
              <div className="mt-1">
                <StatusBadge status={String(evalReport.verdict ?? "PARTIAL")} />
              </div>
            </div>
            <div>
              <div style={{ color: "var(--pt-text-muted)" }}>Top-1 Root Cause Hit</div>
              <div className="mt-1 font-mono font-semibold">
                {evalReport.top_1_root_cause_hit ? "YES (payment-service)" : "NO"}
              </div>
            </div>
            <div>
              <div style={{ color: "var(--pt-text-muted)" }}>Baseline p95</div>
              <div className="mt-1 font-mono font-semibold">
                {String((evalReport.baseline_metrics as Record<string, unknown> | undefined)?.p95_ms ?? "—")} ms
              </div>
            </div>
            <div>
              <div style={{ color: "var(--pt-text-muted)" }}>Post-Recovery p95</div>
              <div className="mt-1 font-mono font-semibold">
                {String((evalReport.post_recovery_metrics as Record<string, unknown> | undefined)?.p95_ms ?? "—")} ms
              </div>
            </div>
            <div>
              <div style={{ color: "var(--pt-text-muted)" }}>Detection Latency</div>
              <div className="mt-1 font-mono font-semibold">
                {evalReport.detection_latency_s !== null ? `${evalReport.detection_latency_s} s` : "—"}
              </div>
            </div>
            <div>
              <div style={{ color: "var(--pt-text-muted)" }}>Affected Orders</div>
              <div className="mt-1 font-mono font-semibold">
                {String(evalReport.affected_transactions_count ?? 0)}
              </div>
            </div>
          </div>
        ) : null}

        {(expQuery.data ?? []).length > 0 ? (
          <div className="mt-4 overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead>
                <tr className="border-b" style={{ borderColor: "var(--pt-border)", color: "var(--pt-text-muted)" }}>
                  <th className="py-1.5 pr-3">Experiment ID</th>
                  <th className="py-1.5 pr-3">Scenario</th>
                  <th className="py-1.5 pr-3">Ground Truth</th>
                  <th className="py-1.5 pr-3">Incident</th>
                  <th className="py-1.5">Status</th>
                </tr>
              </thead>
              <tbody>
                {(expQuery.data ?? []).slice(0, 5).map((exp) => (
                  <tr key={exp.experiment_id} className="border-b last:border-b-0" style={{ borderColor: "var(--pt-border)" }}>
                    <td className="py-1.5 pr-3 font-mono">{exp.experiment_id}</td>
                    <td className="py-1.5 pr-3">{exp.scenario_code}</td>
                    <td className="py-1.5 pr-3 font-mono">
                      {exp.injected_service} / {exp.injected_fault_type}
                    </td>
                    <td className="py-1.5 pr-3 font-mono">{exp.incident_key ?? "—"}</td>
                    <td className="py-1.5">
                      <StatusBadge status={exp.status} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : null}
      </Panel>

      <Panel
        title={`Incident Scenario Catalogue (${scenariosQuery.data?.total_in_catalogue ?? 68} Scenarios)`}
        subtitle={`${scenariosQuery.data?.executable_count ?? 29} EXECUTABLE in local sandbox · ${scenariosQuery.data?.documented_only_count ?? 39} DOCUMENTED_ONLY · ${scenariosQuery.data?.compound_count ?? 5} compound multi-fault scenarios`}
        actions={
          <div className="flex flex-wrap items-center gap-2 text-xs">
            <input
              type="text"
              value={scSearch}
              onChange={(e) => setScSearch(e.target.value)}
              placeholder="Search scenarios..."
              className="rounded border px-2 py-1"
              style={{ backgroundColor: "var(--pt-bg)", borderColor: "var(--pt-border)" }}
            />
            <select
              value={scCategory}
              onChange={(e) => setScCategory(e.target.value)}
              className="rounded border px-2 py-1"
              style={{ backgroundColor: "var(--pt-bg)", borderColor: "var(--pt-border)" }}
            >
              <option value="">All 12 Categories</option>
              {(scenariosQuery.data?.categories ?? []).map((c) => (
                <option key={c} value={c}>
                  {c}
                </option>
              ))}
            </select>
            <label className="flex items-center gap-1 font-medium">
              <input
                type="checkbox"
                checked={scExecOnly}
                onChange={(e) => setScExecOnly(e.target.checked)}
              />
              Executable only
            </label>
          </div>
        }
      >
        <div className="max-h-96 overflow-y-auto">
          <table className="w-full text-left text-sm">
            <thead>
              <tr className="border-b" style={{ borderColor: "var(--pt-border)", color: "var(--pt-text-muted)" }}>
                <th className="py-1.5 pr-3">ID</th>
                <th className="py-1.5 pr-3">Scenario</th>
                <th className="py-1.5 pr-3">Category</th>
                <th className="py-1.5 pr-3">Target Services</th>
                <th className="py-1.5 pr-3">Type</th>
                <th className="py-1.5 text-right">Action</th>
              </tr>
            </thead>
            <tbody>
              {(scenariosQuery.data?.scenarios ?? []).map((sc) => (
                <tr key={sc.scenario_id} className="border-b last:border-b-0" style={{ borderColor: "var(--pt-border)" }}>
                  <td className="py-1.5 pr-3 font-mono font-semibold">{sc.scenario_id}</td>
                  <td className="py-1.5 pr-3">
                    <div className="font-medium">{sc.name}</div>
                    <div className="text-xs" style={{ color: "var(--pt-text-muted)" }}>
                      {sc.description}
                    </div>
                  </td>
                  <td className="py-1.5 pr-3 font-mono text-xs">{sc.category}</td>
                  <td className="py-1.5 pr-3 font-mono text-xs">{sc.affected_services.join(", ")}</td>
                  <td className="py-1.5 pr-3">
                    <StatusBadge status={sc.execution_status === "EXECUTABLE" ? "LIVE" : "PLANNED"} />
                    {sc.compound ? (
                      <span className="ml-1 rounded bg-purple-500/15 px-1.5 py-0.5 font-mono text-xs text-purple-300">
                        COMPOUND
                      </span>
                    ) : null}
                  </td>
                  <td className="py-1.5 text-right">
                    {sc.execution_status === "EXECUTABLE" ? (
                      <button
                        type="button"
                        onClick={() => execScenarioMut.mutate(sc.scenario_id)}
                        className="rounded bg-sky-600 px-2.5 py-1 text-xs font-semibold text-white hover:bg-sky-700"
                      >
                        Execute
                      </button>
                    ) : (
                      <span className="text-xs" style={{ color: "var(--pt-text-muted)" }}>
                        Reference Only
                      </span>
                    )}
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
