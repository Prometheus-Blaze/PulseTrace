import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, FlaskConical, Pause, Play, RotateCcw, ShieldAlert, Square } from "lucide-react";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { ConfirmDialog } from "../components/ConfirmDialog";
import { DataTable, type DataTableColumn } from "../components/DataTable";
import { useToast } from "../components/Toast";
import { ErrorBanner, PageHeader, Panel, StatusBadge, formatTime } from "../components/ui";
import {
  api,
  type ExperimentItem,
  type FaultInjectionItem,
  type ScenarioDefinitionItem,
} from "../lib/api";

function resolveFaultState(f: FaultInjectionItem): string {
  if (f.active) return "ACTIVE";
  if (f.auto_rolled_back) return "EXPIRED";
  return "DEACTIVATED";
}

export function SimulationLabPage() {
  const qc = useQueryClient();
  const { notify } = useToast();

  const [ordersPerMin, setOrdersPerMin] = useState(30);
  const [concurrency, setConcurrency] = useState(2);
  const [durationSec, setDurationSec] = useState(120);
  const [seed, setSeed] = useState(42);
  const [failureProb, setFailureProb] = useState(0);

  const [targetService, setTargetService] = useState("payment-service");
  const [faultType, setFaultType] = useState("db_operation_delay");
  const [intensity, setIntensity] = useState(550);
  const [ttlSeconds, setTtlSeconds] = useState(180);

  const [actionError, setActionError] = useState<string | null>(null);
  const [activeExpId, setActiveExpId] = useState<string | null>(null);
  const [expIncidentKey, setExpIncidentKey] = useState<string | null>(null);
  const [evalReport, setEvalReport] = useState<Record<string, unknown> | null>(null);
  const [scCategory, setScCategory] = useState("");
  const [scExecOnly, setScExecOnly] = useState(false);
  const [scSearch, setScSearch] = useState("");
  const [confirmKind, setConfirmKind] = useState<null | "reset_sim" | "clear_faults">(null);

  const scenariosQuery = useQuery({
    queryKey: ["scenarios", scCategory, scExecOnly, scSearch],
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
  const svcMetricsQuery = useQuery({
    queryKey: ["sim-svc-metrics"],
    queryFn: () => api.telemetryMetrics(15),
    refetchInterval: 4000,
  });
  const svcStatusMap = new Map(
    (svcMetricsQuery.data?.services ?? []).map((s) => [s.service_name, s])
  );

  const runningExp = (expQuery.data ?? []).find((e) => e.status === "RUNNING");
  const latestExp = runningExp ?? expQuery.data?.[0] ?? null;
  const targetSvcHint = runningExp?.injected_service ?? "payment-service";
  const openIncident =
    (incidentsQuery.data ?? []).find(
      (i) => !["Resolved", "Closed"].includes(i.status) && i.affected_service === targetSvcHint
    ) ?? (incidentsQuery.data ?? []).find((i) => !["Resolved", "Closed"].includes(i.status));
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
      notify("Simulation workload started against Northstar O2C services.");
      invalidateAll();
    },
    onError: (e: Error) => setActionError(e.message),
  });

  const pauseMut = useMutation({
    mutationFn: api.simulationPause,
    onSuccess: () => {
      notify("Simulation paused.", "info");
      invalidateAll();
    },
    onError: (e: Error) => setActionError(e.message),
  });

  const resumeMut = useMutation({
    mutationFn: api.simulationResume,
    onSuccess: () => {
      notify("Simulation resumed.");
      invalidateAll();
    },
    onError: (e: Error) => setActionError(e.message),
  });

  const stopMut = useMutation({
    mutationFn: api.simulationStop,
    onSuccess: () => {
      notify("Simulation stopped.", "info");
      invalidateAll();
    },
    onError: (e: Error) => setActionError(e.message),
  });

  const resetMut = useMutation({
    mutationFn: api.simulationReset,
    onSuccess: () => {
      setConfirmKind(null);
      setActionError(null);
      notify("Simulation state reset and active sandbox faults cleared.", "info");
      invalidateAll();
    },
    onError: (e: Error) => {
      setConfirmKind(null);
      setActionError(e.message);
    },
  });

  const execScenarioMut = useMutation({
    mutationFn: (scenarioId: string) => api.executeScenario(scenarioId, { ttl_seconds: 150 }),
    onSuccess: (res) => {
      setActionError(null);
      setActiveExpId(res.experiment_id);
      notify(`Scenario executed (${res.experiment_id}). Monitor telemetry and run detection.`);
      invalidateAll();
    },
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
      notify(`Injected ${faultType} fault into ${targetService} (TTL ${ttlSeconds}s).`, "info");
      invalidateAll();
    },
    onError: (e: Error) => setActionError(e.message),
  });

  const deactivateMut = useMutation({
    mutationFn: (faultId: string) => api.deactivateFault(faultId),
    onSuccess: () => {
      notify("Fault deactivated cleanly.");
      invalidateAll();
    },
    onError: (e: Error) => setActionError(e.message),
  });

  const resetFaultsMut = useMutation({
    mutationFn: api.resetAllFaults,
    onSuccess: () => {
      setConfirmKind(null);
      notify("All active sandbox faults cleared.");
      invalidateAll();
    },
    onError: (e: Error) => {
      setConfirmKind(null);
      setActionError(e.message);
    },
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
      notify(`Experiment ${res.experiment_id} started with payment-service DB delay.`);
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
      notify(`Detection scanned telemetry: ${res.anomalies_detected} anomaly signal(s).`, "info");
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
      notify("Fault deactivated; waiting for healthy recovery windows.");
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
      notify(`Experiment evaluated: verdict ${String(rep.verdict ?? "COMPLETE")}.`);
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

  const faultCols: DataTableColumn<FaultInjectionItem>[] = [
    {
      key: "target_service",
      header: "Target Service",
      minWidth: 165,
      sortValue: (f) => f.target_service,
      render: (f) => <span className="font-mono font-semibold">{f.target_service}</span>,
    },
    {
      key: "fault_type",
      header: "Mechanism",
      minWidth: 180,
      sortValue: (f) => f.fault_type,
      render: (f) => <span className="font-mono text-[13px]">{f.fault_type}</span>,
    },
    {
      key: "intensity",
      header: "Intensity",
      align: "right",
      minWidth: 100,
      sortValue: (f) => f.intensity,
      render: (f) => <span className="font-mono tabular-nums">{f.intensity}</span>,
    },
    {
      key: "state",
      header: "Fault State",
      minWidth: 120,
      sortValue: (f) => resolveFaultState(f),
      render: (f) => <StatusBadge status={resolveFaultState(f)} />,
    },
    {
      key: "target_health",
      header: "Target Service Health (15m)",
      minWidth: 155,
      render: (f) => {
        const svc = svcStatusMap.get(f.target_service);
        if (!svc) {
          return (
            <span className="text-[0.75rem]" style={{ color: "var(--pt-text-muted)" }}>
              NO RECENT SPANS
            </span>
          );
        }
        return (
          <div className="flex flex-wrap items-center gap-1.5">
            <StatusBadge status={svc.status} />
            <span className="font-mono text-[0.72rem]" style={{ color: "var(--pt-text-muted)" }}>
              {svc.p95_ms}ms
            </span>
          </div>
        );
      },
    },
    {
      key: "expires_at",
      header: "Expiry / Window",
      minWidth: 155,
      sortValue: (f) => f.expires_at,
      render: (f) => (
        <span className="font-mono text-[0.75rem]" style={{ color: "var(--pt-text-muted)" }}>
          {formatTime(f.expires_at)}
        </span>
      ),
    },
    {
      key: "action",
      header: "Action",
      align: "right",
      minWidth: 120,
      render: (f) =>
        f.active ? (
          <button
            type="button"
            onClick={() => deactivateMut.mutate(f.fault_id)}
            className="pt-btn pt-btn-secondary pt-btn-sm"
          >
            Deactivate
          </button>
        ) : (
          <span className="text-[12px]" style={{ color: "var(--pt-text-muted)" }}>
            Completed
          </span>
        ),
    },
  ];

  const expCols: DataTableColumn<ExperimentItem>[] = [
    {
      key: "experiment_id",
      header: "Experiment ID",
      minWidth: 175,
      sortValue: (e) => e.experiment_id,
      render: (e) => <span className="font-mono font-semibold">{e.experiment_id}</span>,
    },
    {
      key: "scenario_code",
      header: "Scenario",
      minWidth: 230,
      sortValue: (e) => e.scenario_code,
      render: (e) => <span className="font-mono text-[12.5px]">{e.scenario_code}</span>,
    },
    {
      key: "ground_truth",
      header: "Ground Truth (Evaluator Only)",
      minWidth: 220,
      render: (e) => (
        <span className="font-mono text-[12.5px]" style={{ color: "var(--pt-text-secondary)" }}>
          {e.injected_service} / {e.injected_fault_type}
        </span>
      ),
    },
    {
      key: "incident_key",
      header: "Incident",
      minWidth: 115,
      render: (e) =>
        e.incident_key ? (
          <Link
            to={`/incidents?key=${encodeURIComponent(e.incident_key)}`}
            className="font-mono font-semibold hover:underline"
            style={{ color: "var(--pt-accent)" }}
          >
            {e.incident_key}
          </Link>
        ) : (
          <span style={{ color: "var(--pt-text-muted)" }}>—</span>
        ),
    },
    {
      key: "status",
      header: "Status",
      minWidth: 130,
      sortValue: (e) => e.status,
      render: (e) => <StatusBadge status={e.status} />,
    },
  ];

  const scenarioCols: DataTableColumn<ScenarioDefinitionItem>[] = [
    {
      key: "scenario_id",
      header: "ID",
      minWidth: 108,
      sortValue: (sc) => sc.scenario_id,
      render: (sc) => <span className="font-mono text-[12px] font-bold whitespace-nowrap">{sc.scenario_id}</span>,
    },
    {
      key: "name",
      header: "Scenario & Expected Consequence",
      minWidth: 230,
      sortValue: (sc) => sc.name,
      render: (sc) => (
        <div className="space-y-0.5 py-0.5">
          <div className="text-[13.5px] font-semibold leading-snug">{sc.name}</div>
          <div
            className="text-[12px] leading-snug"
            style={{ color: "var(--pt-text-muted)" }}
          >
            {sc.description}
          </div>
        </div>
      ),
    },
    {
      key: "category",
      header: "Category",
      minWidth: 135,
      sortValue: (sc) => sc.category,
      render: (sc) => (
        <span className="font-mono text-[11.5px] [overflow-wrap:anywhere]">
          {sc.category.replace(/_/g, " ")}
        </span>
      ),
    },
    {
      key: "targets",
      header: "Target Services",
      minWidth: 135,
      sortValue: (sc) => sc.affected_services.join(", "),
      render: (sc) => (
        <span
          className="font-mono text-[11.5px] [overflow-wrap:anywhere]"
          style={{ color: "var(--pt-text-secondary)" }}
        >
          {sc.affected_services.join(", ")}
        </span>
      ),
    },
    {
      key: "type",
      header: "Execution Mode",
      minWidth: 118,
      sortValue: (sc) => sc.execution_status,
      render: (sc) => (
        <div className="flex flex-wrap items-center gap-1">
          <StatusBadge status={sc.execution_status === "EXECUTABLE" ? "LIVE" : "PLANNED"} />
          {sc.compound ? <StatusBadge status="COMPOUND" /> : null}
        </div>
      ),
    },
    {
      key: "action",
      header: "Action",
      align: "right",
      minWidth: 108,
      render: (sc) =>
        sc.execution_status === "EXECUTABLE" ? (
          <button
            type="button"
            disabled={execScenarioMut.isPending}
            onClick={() => execScenarioMut.mutate(sc.scenario_id)}
            className="pt-btn pt-btn-primary pt-btn-sm"
          >
            Execute
          </button>
        ) : (
          <span
            className="inline-block whitespace-nowrap text-[12px]"
            style={{ color: "var(--pt-text-muted)" }}
          >
            Reference Only
          </span>
        ),
    },
  ];

  return (
    <div className="space-y-5">
      <PageHeader
        title="Simulation & Fault Laboratory"
        subtitle="Push fake orders through the system, break a service safely (it auto-turns off), spot what slowed down, and verify recovery."
        actions={
          faultCatalog ? (
            <div className="flex items-center gap-2 text-[13px]">
              <span className="font-medium" style={{ color: "var(--pt-text-muted)" }}>
                Sandbox Guard:
              </span>
              <StatusBadge status={faultCatalog.sandbox_enabled ? "OPERATIONAL" : "ERROR"} />
            </div>
          ) : null
        }
      />

      {actionError ? <ErrorBanner message={actionError} /> : null}

      {activeFaults.length > 0 ? (
        <div
          role="alert"
          className="flex flex-wrap items-center justify-between gap-3 rounded-md border px-4 py-2.5 text-[13.5px]"
          style={{
            backgroundColor: "var(--pt-err-bg)",
            borderColor: "var(--pt-err-border)",
            color: "var(--pt-err)",
          }}
        >
          <div className="flex items-center gap-2 font-semibold">
            <AlertTriangle size={16} aria-hidden="true" />
            <span>
              {activeFaults.length} active fault(s):{" "}
              {activeFaults.map((f) => `${f.target_service} (${f.fault_type})`).join(", ")}
            </span>
          </div>
          <button
            type="button"
            onClick={() => setConfirmKind("clear_faults")}
            className="pt-btn pt-btn-danger pt-btn-sm"
          >
            Emergency Reset All Faults
          </button>
        </div>
      ) : null}

      {/* Section 1: Workload Lifecycle & Fault Injection */}
      <div className="grid gap-5 xl:grid-cols-2">
        <Panel
          title="Simulation Lifecycle & Workload"
          subtitle="Sends fake customer orders (live HTTP loop locally, or quick 8-order bursts on Vercel free tier)"
          actions={activeRun ? <StatusBadge status={activeRun.status} /> : null}
        >
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
            <label className="space-y-1">
              <span className="pt-label block">Orders / Min (1–120)</span>
              <input
                type="number"
                min={1}
                max={120}
                value={ordersPerMin}
                onChange={(e) => setOrdersPerMin(Number(e.target.value))}
                className="pt-input font-mono tabular-nums"
              />
            </label>
            <label className="space-y-1">
              <span className="pt-label block">Concurrency (1–4)</span>
              <input
                type="number"
                min={1}
                max={4}
                value={concurrency}
                onChange={(e) => setConcurrency(Number(e.target.value))}
                className="pt-input font-mono tabular-nums"
              />
            </label>
            <label className="space-y-1">
              <span className="pt-label block">Duration (sec)</span>
              <input
                type="number"
                min={10}
                max={1800}
                value={durationSec}
                onChange={(e) => setDurationSec(Number(e.target.value))}
                className="pt-input font-mono tabular-nums"
              />
            </label>
            <label className="space-y-1">
              <span className="pt-label block">Random Seed</span>
              <input
                type="number"
                value={seed}
                onChange={(e) => setSeed(Number(e.target.value))}
                className="pt-input font-mono tabular-nums"
              />
            </label>
            <label className="space-y-1">
              <span className="pt-label block">Failure Prob (0–1)</span>
              <input
                type="number"
                min={0}
                max={1}
                step={0.05}
                value={failureProb}
                onChange={(e) => setFailureProb(Number(e.target.value))}
                className="pt-input font-mono tabular-nums"
              />
            </label>
          </div>

          <div className="mt-4 flex flex-wrap gap-2">
            <button
              type="button"
              onClick={() => startMut.mutate()}
              disabled={startMut.isPending}
              className="pt-btn pt-btn-primary"
            >
              <Play size={14} /> Start Simulation
            </button>
            <button
              type="button"
              onClick={() => pauseMut.mutate()}
              disabled={!activeRun || activeRun.status !== "RUNNING"}
              className="pt-btn pt-btn-secondary"
            >
              <Pause size={14} /> Pause
            </button>
            <button
              type="button"
              onClick={() => resumeMut.mutate()}
              disabled={!activeRun || activeRun.status !== "PAUSED"}
              className="pt-btn pt-btn-secondary"
            >
              <Play size={14} /> Resume
            </button>
            <button
              type="button"
              onClick={() => stopMut.mutate()}
              disabled={!activeRun || !["RUNNING", "PAUSED"].includes(activeRun.status)}
              className="pt-btn pt-btn-secondary"
            >
              <Square size={14} /> Stop
            </button>
            <button
              type="button"
              onClick={() => setConfirmKind("reset_sim")}
              className="pt-btn pt-btn-danger-outline"
            >
              <RotateCcw size={14} /> Reset All
            </button>
          </div>

          {activeRun ? (
            <div className="pt-subcard mt-4 space-y-2 p-3">
              <div className="flex flex-wrap items-center justify-between gap-2 text-[0.72rem]" style={{ color: "var(--pt-text-muted)" }}>
                <span className="font-mono">
                  Run: {activeRun.run_key} · Rate: {activeRun.orders_per_minute} rpm · Concurrency: {activeRun.concurrency}
                </span>
                <span className="font-mono">
                  Units: orders / ms (n={activeRun.stats.generated ?? 0} samples)
                </span>
              </div>
              <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
              <div>
                <div className="text-[0.7rem] font-semibold uppercase tracking-wide" style={{ color: "var(--pt-text-muted)" }}>
                  Generated
                </div>
                <div className="mt-0.5 font-mono text-[1.1rem] font-bold tabular-nums">
                  {activeRun.stats.generated ?? 0}
                </div>
              </div>
              <div>
                <div className="text-[0.7rem] font-semibold uppercase tracking-wide" style={{ color: "var(--pt-text-muted)" }}>
                  Succeeded
                </div>
                <div className="mt-0.5 font-mono text-[1.1rem] font-bold tabular-nums" style={{ color: "var(--pt-ok)" }}>
                  {activeRun.stats.succeeded ?? 0}
                </div>
              </div>
              <div>
                <div className="text-[0.7rem] font-semibold uppercase tracking-wide" style={{ color: "var(--pt-text-muted)" }}>
                  Failed
                </div>
                <div className="mt-0.5 font-mono text-[1.1rem] font-bold tabular-nums" style={{ color: "var(--pt-err)" }}>
                  {activeRun.stats.failed ?? 0}
                </div>
              </div>
              <div>
                <div className="text-[0.7rem] font-semibold uppercase tracking-wide" style={{ color: "var(--pt-text-muted)" }}>
                  Avg Latency
                </div>
                <div className="mt-0.5 whitespace-nowrap font-mono text-[1.1rem] font-bold tabular-nums">
                  {activeRun.stats.avg_latency_ms ?? 0} ms
                </div>
              </div>
              {activeRun.stats.last_error ? (
                <div className="col-span-full truncate font-mono text-[0.75rem]" style={{ color: "var(--pt-err)" }}>
                  Last error: {activeRun.stats.last_error}
                </div>
              ) : null}
              </div>
            </div>
          ) : null}
        </Panel>

        <Panel
          title="Fault Injection Controls"
          subtitle="Break one service on purpose inside the sandbox — auto-expires after its timer runs out"
        >
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <label className="space-y-1">
              <span className="pt-label block">Target Service</span>
              <select
                value={targetService}
                onChange={(e) => setTargetService(e.target.value)}
                className="pt-select font-mono"
              >
                {(faultCatalog?.supported_services ?? ["payment-service"]).map((svc) => (
                  <option key={svc} value={svc}>
                    {svc}
                  </option>
                ))}
              </select>
            </label>
            <label className="space-y-1">
              <span className="pt-label block">Fault Mechanism</span>
              <select
                value={faultType}
                onChange={(e) => {
                  const ft = e.target.value;
                  setFaultType(ft);
                  const found = faultCatalog?.fault_types.find((f) => f.fault_type === ft);
                  if (found) setIntensity(found.default_intensity);
                }}
                className="pt-select"
              >
                {(faultCatalog?.fault_types ?? []).map((ft) => (
                  <option key={ft.fault_type} value={ft.fault_type}>
                    {ft.label}
                  </option>
                ))}
              </select>
            </label>
            <label className="space-y-1">
              <span className="pt-label block">Intensity (ms or prob)</span>
              <input
                type="number"
                step="any"
                value={intensity}
                onChange={(e) => setIntensity(Number(e.target.value))}
                className="pt-input font-mono tabular-nums"
              />
            </label>
            <label className="space-y-1">
              <span className="pt-label block">Auto-Expiry TTL (sec)</span>
              <input
                type="number"
                min={5}
                max={900}
                value={ttlSeconds}
                onChange={(e) => setTtlSeconds(Number(e.target.value))}
                className="pt-input font-mono tabular-nums"
              />
            </label>
          </div>

          <div className="mt-4 flex flex-wrap gap-2">
            <button
              type="button"
              onClick={() => injectMut.mutate()}
              disabled={injectMut.isPending}
              className="pt-btn pt-btn-warn"
            >
              <ShieldAlert size={14} /> Inject Fault
            </button>
            <button
              type="button"
              onClick={() => setConfirmKind("clear_faults")}
              className="pt-btn pt-btn-secondary"
            >
              <RotateCcw size={14} /> Clear Active Faults
            </button>
          </div>

          <p className="mt-3 text-[12.5px]" style={{ color: "var(--pt-text-muted)" }}>
            All injected faults are confined strictly to the local sandbox environment and automatically roll back after their configured TTL expires.
          </p>
        </Panel>
      </div>

      {/* Section 2: Active & Historical Faults (full width, zero nested vertical scroll) */}
      <Panel
        title="Active & Historical Sandbox Faults"
        subtitle={`${activeFaults.length} active · ${(faultsQuery.data ?? []).length} total recorded`}
      >
        <DataTable
          data={faultsQuery.data ?? []}
          columns={faultCols}
          rowKey={(f) => f.fault_id}
          pageSize={10}
          emptyTitle="No fault injections recorded"
          emptyDescription="Inject a fault above or execute a scenario from the catalogue below."
          ariaLabel="Active and historical faults"
        />
      </Panel>

      {/* Section 3: Guided Experiment & Evaluation Report */}
      <Panel
        title="Guided Experiment: Payment Database Degradation"
        subtitle="Full 4-step test: take baseline → slow down payment DB → detect & diagnose → turn off fault & verify recovery"
        actions={
          <span
            className="inline-flex items-center gap-1.5 font-mono text-[13px] font-semibold"
            style={{ color: "var(--pt-text-muted)" }}
          >
            <FlaskConical size={15} aria-hidden="true" />
            {resolvedExpId ?? "Ready"}
          </span>
        }
      >
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => startExpMut.mutate()}
            className="pt-btn pt-btn-primary"
          >
            1. Capture Baseline &amp; Inject Payment DB Delay
          </button>
          <button
            type="button"
            onClick={() => detectMut.mutate()}
            className="pt-btn pt-btn-secondary"
          >
            2. Run Anomaly Detection &amp; Open Incident
          </button>
          <button
            type="button"
            onClick={() => recoverExpMut.mutate()}
            disabled={!resolvedExpId}
            className="pt-btn pt-btn-secondary"
          >
            3. Deactivate Fault
          </button>
          <button
            type="button"
            onClick={() => evaluateExpMut.mutate()}
            disabled={!resolvedExpId}
            className="pt-btn pt-btn-success"
          >
            4. Verify Recovery &amp; Evaluate
          </button>
          {resolvedIncidentKey ? (
            <Link
              to={`/incidents?key=${encodeURIComponent(resolvedIncidentKey)}`}
              className="ml-auto inline-flex items-center gap-1 text-[13.5px] font-semibold hover:underline"
              style={{ color: "var(--pt-accent)" }}
            >
              Inspect {resolvedIncidentKey} →
            </Link>
          ) : null}
        </div>

        {evalReport ? (
          <div className="pt-subcard mt-4 grid gap-3 p-3.5 sm:grid-cols-2 lg:grid-cols-6">
            <div>
              <div className="text-[11.5px] uppercase tracking-wide" style={{ color: "var(--pt-text-muted)" }}>
                Verdict
              </div>
              <div className="mt-1">
                <StatusBadge status={String(evalReport.verdict ?? "PARTIAL")} />
              </div>
            </div>
            <div>
              <div className="text-[11.5px] uppercase tracking-wide" style={{ color: "var(--pt-text-muted)" }}>
                Top-1 Root Cause Hit
              </div>
              <div className="mt-1 font-mono text-[13.5px] font-bold">
                {evalReport.top_1_root_cause_hit ? "YES (payment-service)" : "NO"}
              </div>
            </div>
            <div>
              <div className="text-[11.5px] uppercase tracking-wide" style={{ color: "var(--pt-text-muted)" }}>
                Baseline p95
              </div>
              <div className="mt-1 font-mono text-[14px] font-bold tabular-nums">
                {String((evalReport.baseline_metrics as Record<string, unknown> | undefined)?.p95_ms ?? "—")} ms
              </div>
            </div>
            <div>
              <div className="text-[11.5px] uppercase tracking-wide" style={{ color: "var(--pt-text-muted)" }}>
                Post-Recovery p95
              </div>
              <div className="mt-1 font-mono text-[14px] font-bold tabular-nums">
                {String((evalReport.post_recovery_metrics as Record<string, unknown> | undefined)?.p95_ms ?? "—")} ms
              </div>
            </div>
            <div>
              <div className="text-[11.5px] uppercase tracking-wide" style={{ color: "var(--pt-text-muted)" }}>
                Detection Latency
              </div>
              <div className="mt-1 font-mono text-[14px] font-bold tabular-nums">
                {evalReport.detection_latency_s !== null ? `${evalReport.detection_latency_s} s` : "—"}
              </div>
            </div>
            <div>
              <div className="text-[11.5px] uppercase tracking-wide" style={{ color: "var(--pt-text-muted)" }}>
                Affected Orders
              </div>
              <div className="mt-1 font-mono text-[14px] font-bold tabular-nums">
                {String(evalReport.affected_transactions_count ?? 0)}
              </div>
            </div>
          </div>
        ) : null}
      </Panel>

      {/* Section 4: Experiment History */}
      <Panel
        title="Experiment Execution History"
        subtitle={`${(expQuery.data ?? []).length} recorded ground-truth isolated experiments`}
      >
        <DataTable
          data={expQuery.data ?? []}
          columns={expCols}
          rowKey={(e) => e.experiment_id}
          pageSize={10}
          emptyTitle="No experiments executed yet"
          emptyDescription="Run the Guided Experiment or execute a scenario from the catalogue below."
          ariaLabel="Experiment history"
        />
      </Panel>

      {/* Section 5: Incident Scenario Catalogue — ZERO nested vertical scroll, explicit column minWidths, pagination */}
      <Panel
        title={`Incident Scenario Catalogue (${scenariosQuery.data?.total_in_catalogue ?? 68} Scenarios)`}
        subtitle={`${scenariosQuery.data?.executable_count ?? 47} can actually run right here · ${scenariosQuery.data?.documented_only_count ?? 21} reference-only · ${scenariosQuery.data?.compound_count ?? 10} multi-fault combo scenarios`}
      >
        <DataTable
          data={scenariosQuery.data?.scenarios ?? []}
          columns={scenarioCols}
          rowKey={(sc) => sc.scenario_id}
          searchPlaceholder="Search scenarios by ID, name, or service..."
          searchText={(sc) =>
            `${sc.scenario_id} ${sc.name} ${sc.description} ${sc.category} ${sc.affected_services.join(" ")}`
          }
          searchValue={scSearch}
          onSearchChange={setScSearch}
          loading={scenariosQuery.isLoading}
          toolbarExtra={
            <>
              <select
                aria-label="Filter scenario category"
                value={scCategory}
                onChange={(e) => setScCategory(e.target.value)}
                className="pt-select w-auto min-w-[180px]"
              >
                <option value="">All 12 Categories</option>
                {(scenariosQuery.data?.categories ?? []).map((c) => (
                  <option key={c} value={c}>
                    {c}
                  </option>
                ))}
              </select>
              <label className="inline-flex cursor-pointer items-center gap-1.5 rounded border px-2.5 py-1.5 text-[13px] font-medium whitespace-nowrap" style={{ borderColor: "var(--pt-border)", backgroundColor: "var(--pt-surface-muted)" }}>
                <input
                  type="checkbox"
                  checked={scExecOnly}
                  onChange={(e) => setScExecOnly(e.target.checked)}
                />
                Executable only
              </label>
            </>
          }
          pageSize={15}
          pageSizeOptions={[10, 15, 25, 50]}
          emptyTitle="No scenarios match your filters"
          emptyDescription="Clear search text or switch category / executable filters to see all 68 definitions."
          ariaLabel="Incident Scenario Catalogue"
        />
      </Panel>

      <ConfirmDialog
        open={confirmKind === "reset_sim"}
        title="Reset Simulation & Sandbox Faults?"
        description="This stops any active traffic generator, clears simulation counters, and deactivates all runtime faults in the local sandbox."
        scopeNote="Environment: local-sandbox · Services: Northstar O2C group"
        confirmLabel="Confirm Reset All"
        variant="danger"
        busy={resetMut.isPending}
        onConfirm={() => resetMut.mutate()}
        onCancel={() => setConfirmKind(null)}
      />

      <ConfirmDialog
        open={confirmKind === "clear_faults"}
        title="Clear All Active Sandbox Faults?"
        description="All active latency, error, and failure fault hooks across all Northstar microservices will be deactivated immediately."
        scopeNote={`${activeFaults.length} active fault(s) in local-sandbox`}
        confirmLabel="Clear Active Faults"
        variant="warn"
        busy={resetFaultsMut.isPending}
        onConfirm={() => resetFaultsMut.mutate()}
        onCancel={() => setConfirmKind(null)}
      />
    </div>
  );
}
