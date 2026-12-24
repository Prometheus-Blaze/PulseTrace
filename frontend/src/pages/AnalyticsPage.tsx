import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Download, Play } from "lucide-react";
import { useState } from "react";
import { DataTable, type DataTableColumn } from "../components/DataTable";
import { useToast } from "../components/Toast";
import { EmptyState, ErrorBanner, KpiCard, PageHeader, Panel, StatusBadge, formatTime } from "../components/ui";
import { api } from "../lib/api";

export function AnalyticsPage() {
  const qc = useQueryClient();
  const { notify } = useToast();
  const [windowDays, setWindowDays] = useState(30);
  const [businessUnit, setBusinessUnit] = useState("");
  const [severity, setSeverity] = useState("");
  const [viewMode, setViewMode] = useState<"executive" | "engineering">("executive");
  const [benchmarkSeed, setBenchmarkSeed] = useState(42);
  const [benchmarkSuite, setBenchmarkSuite] = useState<"v1" | "v2" | "v3">("v3");
  const [error, setError] = useState<string | null>(null);

  const summaryQuery = useQuery({
    queryKey: ["analytics-summary", windowDays, businessUnit, severity],
    queryFn: () =>
      api.analyticsSummary({
        window_days: windowDays,
        business_unit: businessUnit || undefined,
        severity: severity || undefined,
      }),
    refetchInterval: 8000,
  });

  const benchmarksQuery = useQuery({
    queryKey: ["benchmarks"],
    queryFn: api.benchmarks,
  });

  const runBenchMut = useMutation({
    mutationFn: () => api.runBenchmark(benchmarkSeed, true, benchmarkSuite),
    onSuccess: (res) => {
      setError(null);
      notify(`Benchmark ${res.benchmark_key} (${benchmarkSuite}) completed.`);
      qc.invalidateQueries({ queryKey: ["benchmarks"] });
    },
    onError: (e: Error) => setError(e.message),
  });

  const handleCsvDownload = async () => {
    try {
      setError(null);
      await api.downloadAnalyticsCsv(windowDays);
      notify("Exported pulsetrace-analytics.csv.");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to download CSV.");
    }
  };

  const data = summaryQuery.data as Record<string, any> | undefined;
  const incKpis = data?.incident_kpis ?? {};
  const sloSummary = data?.slo_sla_summary ?? {};
  const chgKpis = data?.change_kpis ?? {};
  const svcPerf = data?.service_performance ?? {};
  const procKpis = data?.process_kpis ?? {};
  const intgKpis = data?.integration_kpis ?? {};
  const jobKpis = data?.job_kpis ?? {};
  const latestBench = benchmarksQuery.data?.[0];

  const sloCols: DataTableColumn<Record<string, any>>[] = [
    {
      key: "slo_key",
      header: "Key",
      minWidth: 165,
      sortValue: (s) => s.slo_key,
      render: (s) => <span className="font-mono font-bold">{s.slo_key}</span>,
    },
    {
      key: "objective_type",
      header: "Type",
      minWidth: 85,
      sortValue: (s) => s.objective_type,
      render: (s) => <span className="font-mono text-[12px]">{s.objective_type}</span>,
    },
    {
      key: "name",
      header: "Objective",
      minWidth: 260,
      sortValue: (s) => s.name,
      render: (s) => (
        <div>
          <div className="font-medium">{s.name}</div>
          {viewMode === "engineering" ? (
            <div className="font-mono text-[11.5px]" style={{ color: "var(--pt-text-muted)" }}>
              {s.calculation_methodology}
            </div>
          ) : null}
        </div>
      ),
    },
    {
      key: "actual",
      header: "Actual / Target",
      align: "right",
      minWidth: 140,
      sortValue: (s) => s.actual_value ?? -1,
      render: (s) => (
        <span className="font-mono tabular-nums">
          {s.actual_value ?? "—"} / {s.target_value}
        </span>
      ),
    },
    {
      key: "sample_size",
      header: "Samples",
      align: "right",
      minWidth: 95,
      sortValue: (s) => s.sample_size,
      render: (s) => <span className="font-mono tabular-nums">{s.sample_size}</span>,
    },
    {
      key: "budget",
      header: "Budget Consumed",
      align: "right",
      minWidth: 135,
      sortValue: (s) => s.error_budget_consumed_pct ?? -1,
      render: (s) => (
        <span className="font-mono tabular-nums">
          {s.error_budget_consumed_pct !== null ? `${s.error_budget_consumed_pct}%` : "—"}
        </span>
      ),
    },
    {
      key: "status",
      header: "Status",
      minWidth: 115,
      render: (s) => <StatusBadge status={s.breached ? "ERROR" : s.met ? "OK" : "PARTIAL"} />,
    },
  ];

  const teamCols: DataTableColumn<Record<string, any>>[] = [
    {
      key: "team",
      header: "Team",
      minWidth: 170,
      sortValue: (t) => t.team,
      render: (t) => <span className="font-mono font-semibold">{t.team}</span>,
    },
    {
      key: "open",
      header: "Open",
      align: "right",
      minWidth: 85,
      sortValue: (t) => t.open,
      render: (t) => <span className="font-mono tabular-nums">{t.open}</span>,
    },
    {
      key: "resolved",
      header: "Resolved",
      align: "right",
      minWidth: 95,
      sortValue: (t) => t.resolved,
      render: (t) => <span className="font-mono tabular-nums">{t.resolved}</span>,
    },
    {
      key: "total",
      header: "Total",
      align: "right",
      minWidth: 85,
      sortValue: (t) => t.total,
      render: (t) => <span className="font-mono font-bold tabular-nums">{t.total}</span>,
    },
  ];

  return (
    <div className="space-y-5">
      <PageHeader
        title="Enterprise Analytics, SLOs & Benchmarks"
        subtitle="The report card: how fast bugs get caught and fixed, whether uptime goals are met, and accuracy scores from our benchmark suite."
        actions={
          <>
            <div className="flex overflow-hidden rounded border" style={{ borderColor: "var(--pt-border)" }}>
              {(["executive", "engineering"] as const).map((m) => (
                <button
                  key={m}
                  type="button"
                  onClick={() => setViewMode(m)}
                  className="cursor-pointer px-3 py-1.5 text-[13px] font-semibold capitalize"
                  style={{
                    backgroundColor: viewMode === m ? "var(--pt-accent-soft)" : "var(--pt-surface)",
                    color: viewMode === m ? "var(--pt-accent)" : "var(--pt-text-secondary)",
                  }}
                >
                  {m} View
                </button>
              ))}
            </div>
            <select
              aria-label="Filter business unit"
              value={businessUnit}
              onChange={(e) => setBusinessUnit(e.target.value)}
              className="pt-select w-auto min-w-[165px]"
            >
              <option value="">All Business Units</option>
              {["COMMERCE", "SUPPLY_CHAIN", "FINANCE", "MANUFACTURING", "CORPORATE"].map((b) => (
                <option key={b} value={b}>
                  {b}
                </option>
              ))}
            </select>
            <select
              aria-label="Filter severity"
              value={severity}
              onChange={(e) => setSeverity(e.target.value)}
              className="pt-select w-auto min-w-[135px]"
            >
              <option value="">All Severities</option>
              {["critical", "high", "medium", "low"].map((s) => (
                <option key={s} value={s}>
                  {s}
                </option>
              ))}
            </select>
            <select
              aria-label="Select analytics window"
              value={windowDays}
              onChange={(e) => setWindowDays(Number(e.target.value))}
              className="pt-select w-auto min-w-[120px] font-mono"
            >
              {[7, 30, 90].map((d) => (
                <option key={d} value={d}>
                  {d}d Window
                </option>
              ))}
            </select>
            <button type="button" onClick={handleCsvDownload} className="pt-btn pt-btn-primary">
              <Download size={15} /> Export CSV
            </button>
          </>
        }
      />

      {error ? <ErrorBanner message={error} /> : null}

      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <KpiCard
          label="MTTD / MTTA / MTTR"
          value={`${incKpis.mttr_seconds ?? "—"} s`}
          hint={`MTTD ${incKpis.mttd_seconds ?? "—"}s · MTTA ${incKpis.mtta_seconds ?? "—"}s`}
        />
        <KpiCard
          label="SLO / SLA Compliance"
          value={`${sloSummary.slo_attainment_pct ?? "—"}%`}
          hint={`SLA ${sloSummary.sla_compliance_pct ?? "—"}% · ${sloSummary.breached_count ?? 0} breached`}
          tone={(sloSummary.breached_count ?? 0) > 0 ? "err" : "ok"}
        />
        <KpiCard
          label="Business Process Completion"
          value={`${procKpis.business_process_completion_rate_pct ?? "—"}%`}
          hint={`${procKpis.completed_transactions ?? 0} / ${procKpis.total_transactions ?? 0} tx completed`}
        />
        <KpiCard
          label="Change Failure Rate"
          value={`${((chgKpis.change_failure_rate ?? 0) * 100).toFixed(1)}%`}
          hint={`${chgKpis.total_deployments ?? 0} deploys · Integration OK ${intgKpis.integration_success_rate_pct ?? "—"}%`}
        />
      </div>

      <Panel
        title="Technical SLOs & Contractual SLAs"
        subtitle="Clear uptime targets and how much room for error is left in each window"
      >
        <DataTable
          data={sloSummary.objectives ?? []}
          columns={sloCols}
          rowKey={(s) => String(s.slo_key)}
          searchPlaceholder="Filter objectives..."
          searchText={(s) => `${s.slo_key} ${s.name} ${s.objective_type}`}
          paginate={false}
          emptyTitle="No SLO definitions available"
          ariaLabel="Technical SLOs and Contractual SLAs"
        />
      </Panel>

      {viewMode === "engineering" ? (
        <div className="grid gap-5 lg:grid-cols-2">
          <Panel
            title="Team Workload & Recurrence"
            subtitle={`Recurrence ratio: ${((incKpis.incident_recurrence_rate ?? 0) * 100).toFixed(1)}%`}
          >
            <DataTable
              data={incKpis.team_workload ?? []}
              columns={teamCols}
              rowKey={(t) => String(t.team)}
              paginate={false}
              emptyTitle="No team incidents recorded"
              ariaLabel="Team workload"
            />
          </Panel>

          <Panel
            title="Job & Process Health Breakdown"
            subtitle={`Jobs OK: ${jobKpis.job_execution_success_rate_pct ?? "—"}% (${jobKpis.total_runs ?? 0} runs)`}
          >
            <div className="divide-y text-[13px]" style={{ borderColor: "var(--pt-border)" }}>
              {(procKpis.by_process ?? []).map((p: Record<string, any>) => (
                <div key={p.process_code} className="flex flex-wrap items-center justify-between gap-2 py-2.5">
                  <span className="font-mono font-bold">{p.process_code}</span>
                  <span className="font-mono tabular-nums">
                    {p.completed}/{p.total} OK ({p.completion_rate_pct}%) · Fail {p.failed} · Comp {p.compensated}
                  </span>
                </div>
              ))}
              <div className="pt-3 font-mono text-[12px]" style={{ color: "var(--pt-text-muted)" }}>
                Overall service telemetry availability: {svcPerf.overall_success_rate_pct ?? "—"}% · p95{" "}
                {svcPerf.overall_p95_ms ?? "—"} ms
              </div>
            </div>
          </Panel>
        </div>
      ) : null}

      <Panel
        title="Scientific Scenario Benchmark Suite"
        subtitle="Tests how accurately PulseTrace catches faults and picks the real root cause across healthy, noisy, and compound cases"
        actions={
          <>
            <select
              value={benchmarkSuite}
              onChange={(e) => setBenchmarkSuite(e.target.value as "v1" | "v2" | "v3")}
              className="pt-select w-auto min-w-[260px] font-mono"
              aria-label="Benchmark Suite Version"
            >
              <option value="v3">Benchmark v3 (Generalisation + 8-Tier Ablation)</option>
              <option value="v2">Benchmark v2 (101 cases + 4-Tier Ablation)</option>
              <option value="v1">Benchmark v1 (16 quick cases)</option>
            </select>
            <input
              type="number"
              value={benchmarkSeed}
              onChange={(e) => setBenchmarkSeed(Number(e.target.value) || 42)}
              className="pt-input w-24 font-mono tabular-nums"
              aria-label="Benchmark Seed"
            />
            <button
              type="button"
              onClick={() => runBenchMut.mutate()}
              disabled={runBenchMut.isPending}
              className="pt-btn pt-btn-success"
            >
              <Play size={14} /> {runBenchMut.isPending ? "Running..." : "Run Benchmark Suite"}
            </button>
          </>
        }
      >
        {latestBench ? (
          <div className="space-y-4">
            {latestBench.summary.suite_version === "v3" ? (
              <div className="space-y-4">
                <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
                  <KpiCard
                    label="Run / Total Cases"
                    value={latestBench.benchmark_key}
                    hint={`${String(latestBench.summary.cases_evaluated)} cases · ${String((latestBench.summary.operational_performance as any)?.wall_time_seconds ?? "—")}s wall`}
                  />
                  <KpiCard
                    label="Param Gen Recall / FPR"
                    value={`${String((latestBench.summary.splits as any)?.param_generalisation?.recall ?? "—")} / ${String((latestBench.summary.splits as any)?.param_generalisation?.fpr ?? "—")}`}
                    hint={`Top-1 RCA: ${String((latestBench.summary.splits as any)?.param_generalisation?.top_1_accuracy ?? "—")}`}
                    tone="ok"
                  />
                  <KpiCard
                    label="Scenario Gen Recall / Top-1"
                    value={`${String((latestBench.summary.splits as any)?.scenario_generalisation?.recall ?? "—")} / ${String((latestBench.summary.splits as any)?.scenario_generalisation?.top_1_accuracy ?? "—")}`}
                    hint="Withheld scenario families"
                    tone="ok"
                  />
                  <KpiCard
                    label="SQLite WAL Microbench"
                    value={`${String((latestBench.summary.operational_performance as any)?.file_wal_sqlite_ingest_spans_per_sec ?? "—")} sp/s`}
                    hint={`Git ${(latestBench.summary.reproducibility_manifest as any)?.git_commit ?? "—"} · Seed ${latestBench.seed}`}
                  />
                </div>

                <div className="grid gap-4 xl:grid-cols-2">
                  <div className="space-y-2">
                    <div className="text-[13.5px] font-bold">Detection Confusion Matrices &amp; 95% CIs</div>
                    <DataTable
                      data={Object.entries(
                        (latestBench.summary.detection_strategies as Record<string, any>) ?? {}
                      ).map(([name, st]) => ({ name, ...st }))}
                      columns={[
                        { key: "name", header: "Strategy", minWidth: 165, render: (r) => <span className="font-mono font-semibold">{r.name}</span> },
                        { key: "cm", header: "TP/FP/FN/TN", minWidth: 115, render: (r) => <span className="font-mono text-[12px] tabular-nums">{`${r.confusion_matrix?.tp}/${r.confusion_matrix?.fp}/${r.confusion_matrix?.fn}/${r.confusion_matrix?.tn}`}</span> },
                        { key: "precision", header: "Prec", align: "right", minWidth: 70, render: (r) => <span className="font-mono tabular-nums">{r.precision}</span> },
                        { key: "recall", header: "Recall", align: "right", minWidth: 75, render: (r) => <span className="font-mono tabular-nums">{r.recall}</span> },
                        { key: "f1_score", header: "F1", align: "right", minWidth: 70, render: (r) => <span className="font-mono font-bold tabular-nums">{r.f1_score}</span> },
                        { key: "false_positive_rate", header: "FPR", align: "right", minWidth: 70, render: (r) => <span className="font-mono tabular-nums">{r.false_positive_rate}</span> },
                      ]}
                      rowKey={(r) => r.name}
                      paginate={false}
                      ariaLabel="Benchmark v3 Detection Confusion Matrices"
                    />
                  </div>

                  <div className="space-y-2">
                    <div className="text-[13.5px] font-bold">8-Tier RCA Ablation (incl. Perturbed CMDB)</div>
                    <DataTable
                      data={Object.entries(
                        (latestBench.summary.rca_ablation_v3 as Record<string, any>) ?? {}
                      ).map(([tier, ab]) => ({ tier, ...ab }))}
                      columns={[
                        { key: "tier", header: "Tier", minWidth: 195, render: (r) => <span className="font-mono font-semibold">{r.tier}</span> },
                        { key: "top_1_accuracy", header: "Top-1", align: "right", minWidth: 75, render: (r) => <span className="font-mono tabular-nums">{r.top_1_accuracy}</span> },
                        { key: "top_3_accuracy", header: "Top-3", align: "right", minWidth: 75, render: (r) => <span className="font-mono tabular-nums">{r.top_3_accuracy}</span> },
                        { key: "mrr", header: "MRR", align: "right", minWidth: 70, render: (r) => <span className="font-mono tabular-nums">{r.mrr}</span> },
                        { key: "process_attribution_accuracy", header: "Proc Attr", align: "right", minWidth: 90, render: (r) => <span className="font-mono font-bold tabular-nums">{r.process_attribution_accuracy}</span> },
                      ]}
                      rowKey={(r) => r.tier}
                      paginate={false}
                      ariaLabel="Benchmark v3 8-Tier RCA Ablation"
                    />
                  </div>
                </div>
              </div>
            ) : latestBench.summary.suite_version === "v2" ? (
              <div className="space-y-4">
                <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
                  <KpiCard
                    label="Run / Total Cases"
                    value={latestBench.benchmark_key}
                    hint={`${String(latestBench.summary.cases_evaluated)} cases · ${String((latestBench.summary.operational_performance as any)?.wall_time_seconds ?? "—")}s wall`}
                  />
                  <KpiCard
                    label="Held-Out Recall / FPR"
                    value={`${String((latestBench.summary.splits as any)?.held_out_test?.recall ?? "—")} / ${String((latestBench.summary.splits as any)?.held_out_test?.fpr ?? "—")}`}
                    hint={`Top-1 RCA: ${String((latestBench.summary.splits as any)?.held_out_test?.top_1_accuracy ?? "—")}`}
                    tone="ok"
                  />
                  <KpiCard
                    label="Combined Multi-Signal F1"
                    value={String((latestBench.summary.detection_strategies as any)?.combined_multisignal?.f1_score ?? "—")}
                    hint={`Static F1: ${String((latestBench.summary.detection_strategies as any)?.static_threshold?.f1_score ?? "—")} (FPR ${String((latestBench.summary.detection_strategies as any)?.static_threshold?.false_positive_rate ?? "—")})`}
                  />
                  <KpiCard
                    label="SQLite WAL Microbench"
                    value={`${String((latestBench.summary.operational_performance as any)?.file_wal_sqlite_ingest_spans_per_sec ?? "—")} sp/s`}
                    hint={`Detector: ${String((latestBench.summary.operational_performance as any)?.detector_latency_ms_mean ?? "—")} ms avg`}
                  />
                </div>

                <div className="grid gap-4 xl:grid-cols-2">
                  <div className="space-y-2">
                    <div className="text-[13.5px] font-bold">Detection Strategy Comparison (101 Runs)</div>
                    <DataTable
                      data={Object.entries(
                        (latestBench.summary.detection_strategies as Record<string, any>) ?? {}
                      ).map(([name, st]) => ({ name, ...st }))}
                      columns={[
                        { key: "name", header: "Strategy", minWidth: 170, render: (r) => <span className="font-mono font-semibold">{r.name}</span> },
                        { key: "precision", header: "Precision", align: "right", minWidth: 95, render: (r) => <span className="font-mono tabular-nums">{r.precision}</span> },
                        { key: "recall", header: "Recall", align: "right", minWidth: 85, render: (r) => <span className="font-mono tabular-nums">{r.recall}</span> },
                        { key: "f1_score", header: "F1", align: "right", minWidth: 80, render: (r) => <span className="font-mono font-bold tabular-nums">{r.f1_score}</span> },
                        { key: "false_positive_rate", header: "FPR", align: "right", minWidth: 80, render: (r) => <span className="font-mono tabular-nums">{r.false_positive_rate}</span> },
                      ]}
                      rowKey={(r) => r.name}
                      paginate={false}
                      ariaLabel="Detection Strategy Comparison"
                    />
                  </div>

                  <div className="space-y-2">
                    <div className="text-[13.5px] font-bold">Progressive RCA Ablation (held_out_test)</div>
                    <DataTable
                      data={Object.entries(
                        (latestBench.summary.rca_ablation as Record<string, any>) ?? {}
                      ).map(([tier, ab]) => ({ tier, ...ab }))}
                      columns={[
                        { key: "tier", header: "Tier", minWidth: 175, render: (r) => <span className="font-mono font-semibold">{r.tier}</span> },
                        { key: "top_1_accuracy", header: "Top-1", align: "right", minWidth: 85, render: (r) => <span className="font-mono tabular-nums">{r.top_1_accuracy}</span> },
                        { key: "top_3_accuracy", header: "Top-3", align: "right", minWidth: 85, render: (r) => <span className="font-mono tabular-nums">{r.top_3_accuracy}</span> },
                        { key: "mrr", header: "MRR", align: "right", minWidth: 80, render: (r) => <span className="font-mono tabular-nums">{r.mrr}</span> },
                        { key: "process_attribution_accuracy", header: "Process Attr", align: "right", minWidth: 110, render: (r) => <span className="font-mono font-bold tabular-nums">{r.process_attribution_accuracy}</span> },
                      ]}
                      rowKey={(r) => r.tier}
                      paginate={false}
                      ariaLabel="Progressive RCA Ablation"
                    />
                  </div>
                </div>
              </div>
            ) : (
              <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
                <KpiCard
                  label="Run / Seed"
                  value={latestBench.benchmark_key}
                  hint={`Seed ${latestBench.seed} · ${formatTime(latestBench.created_at)}`}
                />
                <KpiCard
                  label="Detection F1 (EWMA)"
                  value={String((latestBench.summary.detection as any)?.statistical_ewma?.f1_score ?? "—")}
                  hint={`Static F1: ${String((latestBench.summary.detection as any)?.static_threshold_baseline?.f1_score ?? "—")}`}
                  tone="ok"
                />
                <KpiCard
                  label="Top-1 / Top-3 RCA"
                  value={`${String((latestBench.summary.root_cause_ranking as any)?.top_1_accuracy ?? "—")} / ${String((latestBench.summary.root_cause_ranking as any)?.top_3_accuracy ?? "—")}`}
                  hint={`MRR ${String((latestBench.summary.root_cause_ranking as any)?.mean_reciprocal_rank ?? "—")}`}
                />
                <KpiCard
                  label="Compound Top-1 / Top-3"
                  value={`${String((latestBench.summary.root_cause_ranking as any)?.compound_top_1_accuracy ?? "—")} / ${String((latestBench.summary.root_cause_ranking as any)?.compound_top_3_accuracy ?? "—")}`}
                />
                <KpiCard
                  label="Impact Recall & Recovery"
                  value={`${String((latestBench.summary.business_impact as any)?.affected_process_recall ?? "—")} · ${String((latestBench.summary.recovery_validation as any)?.checks_passed ?? 0)}/${String((latestBench.summary.recovery_validation as any)?.checks_total ?? 0)}`}
                />
              </div>
            )}

            <details className="pt-subcard p-3" open>
              <summary className="cursor-pointer text-[13px] font-semibold">
                Machine-Readable Benchmark Report (Markdown)
              </summary>
              <pre
                className="pt-scroll-x mt-2 rounded border p-3 font-mono text-[12px] leading-relaxed"
                style={{ backgroundColor: "var(--pt-surface)", borderColor: "var(--pt-border)" }}
              >
                {latestBench.report_markdown}
              </pre>
            </details>
          </div>
        ) : (
          <EmptyState
            title="No benchmark runs recorded yet"
            description="Click 'Run Benchmark Suite' to execute the isolated multi-scenario benchmark evaluation."
          />
        )}
      </Panel>
    </div>
  );
}
