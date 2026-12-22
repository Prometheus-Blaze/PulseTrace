import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Download, Play } from "lucide-react";
import { useState } from "react";
import { ErrorBanner, Panel, StatusBadge, formatTime } from "../components/ui";
import { api } from "../lib/api";

function MetricCard({
  label,
  value,
  hint,
  accent = "normal",
}: {
  label: string;
  value: string;
  hint: string;
  accent?: "normal" | "success" | "danger";
}) {
  const valColor =
    accent === "danger" ? "var(--pt-err)" : accent === "success" ? "var(--pt-ok)" : "var(--pt-text)";
  return (
    <div
      className="rounded-md border p-4"
      style={{ backgroundColor: "var(--pt-surface)", borderColor: "var(--pt-border)" }}
    >
      <div className="text-xs font-semibold uppercase tracking-wider" style={{ color: "var(--pt-text-muted)" }}>
        {label}
      </div>
      <div className="mt-1 font-mono text-2xl font-bold" style={{ color: valColor }}>
        {value}
      </div>
      <div className="mt-1 text-xs" style={{ color: "var(--pt-text-muted)" }}>
        {hint}
      </div>
    </div>
  );
}

export function AnalyticsPage() {
  const qc = useQueryClient();
  const [windowDays, setWindowDays] = useState(30);
  const [businessUnit, setBusinessUnit] = useState("");
  const [severity, setSeverity] = useState("");
  const [viewMode, setViewMode] = useState<"executive" | "engineering">("executive");
  const [benchmarkSeed, setBenchmarkSeed] = useState(42);
  const [benchmarkSuite, setBenchmarkSuite] = useState<"v1" | "v2">("v2");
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
    onSuccess: () => {
      setError(null);
      qc.invalidateQueries({ queryKey: ["benchmarks"] });
    },
    onError: (e: Error) => setError(e.message),
  });

  const handleCsvDownload = async () => {
    try {
      setError(null);
      await api.downloadAnalyticsCsv(windowDays);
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

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-3xl font-bold tracking-tight">Enterprise Analytics, SLOs &amp; Benchmarks</h1>
          <p className="mt-0.5 text-base" style={{ color: "var(--pt-text-muted)" }}>
            Measured MTTD/MTTA/MTTR, error budgets, change failure rates, process completion, and benchmark suites.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2 text-sm">
          <div className="flex overflow-hidden rounded border" style={{ borderColor: "var(--pt-border)" }}>
            {(["executive", "engineering"] as const).map((m) => (
              <button
                key={m}
                type="button"
                onClick={() => setViewMode(m)}
                className="px-3 py-1.5 font-semibold capitalize"
                style={{
                  backgroundColor: viewMode === m ? "var(--pt-accent-soft)" : "var(--pt-surface)",
                }}
              >
                {m} View
              </button>
            ))}
          </div>

          <select
            value={businessUnit}
            onChange={(e) => setBusinessUnit(e.target.value)}
            className="rounded border px-2.5 py-1.5"
            style={{ backgroundColor: "var(--pt-surface)", borderColor: "var(--pt-border)" }}
          >
            <option value="">All Business Units</option>
            {["COMMERCE", "SUPPLY_CHAIN", "FINANCE", "MANUFACTURING", "CORPORATE"].map((b) => (
              <option key={b} value={b}>
                {b}
              </option>
            ))}
          </select>

          <select
            value={severity}
            onChange={(e) => setSeverity(e.target.value)}
            className="rounded border px-2.5 py-1.5"
            style={{ backgroundColor: "var(--pt-surface)", borderColor: "var(--pt-border)" }}
          >
            <option value="">All Severities</option>
            {["critical", "high", "medium", "low"].map((s) => (
              <option key={s} value={s}>
                {s}
              </option>
            ))}
          </select>

          <select
            value={windowDays}
            onChange={(e) => setWindowDays(Number(e.target.value))}
            className="rounded border px-2.5 py-1.5 font-mono"
            style={{ backgroundColor: "var(--pt-surface)", borderColor: "var(--pt-border)" }}
          >
            {[7, 30, 90].map((d) => (
              <option key={d} value={d}>
                {d}d Window
              </option>
            ))}
          </select>

          <button
            type="button"
            onClick={handleCsvDownload}
            className="inline-flex items-center gap-1.5 rounded bg-sky-600 px-3 py-1.5 font-semibold text-white hover:bg-sky-700"
          >
            <Download size={16} /> Export CSV
          </button>
        </div>
      </div>

      {error ? <ErrorBanner message={error} /> : null}

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <MetricCard
          label="MTTD / MTTA / MTTR"
          value={`${incKpis.mttr_seconds ?? "—"} s`}
          hint={`MTTD ${incKpis.mttd_seconds ?? "—"}s · MTTA ${incKpis.mtta_seconds ?? "—"}s`}
        />
        <MetricCard
          label="SLO / SLA Compliance"
          value={`${sloSummary.slo_attainment_pct ?? "—"}%`}
          hint={`SLA ${sloSummary.sla_compliance_pct ?? "—"}% · ${sloSummary.breached_count ?? 0} breached`}
          accent={(sloSummary.breached_count ?? 0) > 0 ? "danger" : "success"}
        />
        <MetricCard
          label="Business Process Completion"
          value={`${procKpis.business_process_completion_rate_pct ?? "—"}%`}
          hint={`${procKpis.completed_transactions ?? 0} / ${procKpis.total_transactions ?? 0} tx completed`}
        />
        <MetricCard
          label="Change Failure Rate"
          value={`${((chgKpis.change_failure_rate ?? 0) * 100).toFixed(1)}%`}
          hint={`${chgKpis.total_deployments ?? 0} deploys · Integration OK ${intgKpis.integration_success_rate_pct ?? "—"}%`}
        />
      </div>

      <Panel
        title="Technical SLOs & Contractual SLAs"
        subtitle="Explicit live error budget calculations over rolling evaluation windows"
      >
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead>
              <tr className="border-b" style={{ borderColor: "var(--pt-border)", color: "var(--pt-text-muted)" }}>
                <th className="py-2 pr-3">Key</th>
                <th className="py-2 pr-3">Type</th>
                <th className="py-2 pr-3">Objective</th>
                <th className="py-2 pr-3">Actual / Target</th>
                <th className="py-2 pr-3">Samples</th>
                <th className="py-2 pr-3">Budget Consumed</th>
                <th className="py-2">Status</th>
              </tr>
            </thead>
            <tbody>
              {(sloSummary.objectives ?? []).map((s: Record<string, any>) => (
                <tr key={s.slo_key} className="border-b last:border-b-0" style={{ borderColor: "var(--pt-border)" }}>
                  <td className="py-2 pr-3 font-mono font-semibold">{s.slo_key}</td>
                  <td className="py-2 pr-3 font-mono text-xs">{s.objective_type}</td>
                  <td className="py-2 pr-3">
                    <div>{s.name}</div>
                    {viewMode === "engineering" ? (
                      <div className="font-mono text-xs" style={{ color: "var(--pt-text-muted)" }}>
                        {s.calculation_methodology}
                      </div>
                    ) : null}
                  </td>
                  <td className="py-2 pr-3 font-mono">
                    {s.actual_value ?? "—"} / {s.target_value}
                  </td>
                  <td className="py-2 pr-3 font-mono">{s.sample_size}</td>
                  <td className="py-2 pr-3 font-mono">
                    {s.error_budget_consumed_pct !== null ? `${s.error_budget_consumed_pct}%` : "—"}
                  </td>
                  <td className="py-2">
                    <StatusBadge status={s.breached ? "ERROR" : s.met ? "OK" : "PARTIAL"} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Panel>

      {viewMode === "engineering" ? (
        <div className="grid gap-5 lg:grid-cols-2">
          <Panel title="Team Workload & Recurrence" subtitle={`Recurrence ratio: ${((incKpis.incident_recurrence_rate ?? 0) * 100).toFixed(1)}%`}>
            <table className="w-full text-left text-sm">
              <thead>
                <tr className="border-b" style={{ borderColor: "var(--pt-border)", color: "var(--pt-text-muted)" }}>
                  <th className="py-1.5 pr-3">Team</th>
                  <th className="py-1.5 pr-3">Open</th>
                  <th className="py-1.5 pr-3">Resolved</th>
                  <th className="py-1.5">Total</th>
                </tr>
              </thead>
              <tbody>
                {(incKpis.team_workload ?? []).map((t: Record<string, any>) => (
                  <tr key={t.team} className="border-b last:border-b-0" style={{ borderColor: "var(--pt-border)" }}>
                    <td className="py-1.5 pr-3 font-mono">{t.team}</td>
                    <td className="py-1.5 pr-3 font-mono">{t.open}</td>
                    <td className="py-1.5 pr-3 font-mono">{t.resolved}</td>
                    <td className="py-1.5 font-mono font-semibold">{t.total}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </Panel>

          <Panel title="Job & Process Health Breakdown" subtitle={`Jobs OK: ${jobKpis.job_execution_success_rate_pct ?? "—"}% (${jobKpis.total_runs ?? 0} runs)`}>
            <div className="space-y-2 text-sm">
              {(procKpis.by_process ?? []).map((p: Record<string, any>) => (
                <div key={p.process_code} className="flex items-center justify-between border-b pb-1.5 last:border-b-0" style={{ borderColor: "var(--pt-border)" }}>
                  <span className="font-mono font-semibold">{p.process_code}</span>
                  <span className="font-mono">
                    {p.completed}/{p.total} OK ({p.completion_rate_pct}%) · Fail {p.failed} · Comp {p.compensated}
                  </span>
                </div>
              ))}
              <div className="pt-2 font-mono text-xs" style={{ color: "var(--pt-text-muted)" }}>
                Overall service telemetry availability: {svcPerf.overall_success_rate_pct ?? "—"}% · p95{" "}
                {svcPerf.overall_p95_ms ?? "—"} ms
              </div>
            </div>
          </Panel>
        </div>
      ) : null}

      <Panel
        title="Scientific Scenario Benchmark Suite"
        subtitle="Reproducible isolated evaluation across normal controls, single faults, compound scenarios, & ablation tiers"
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <select
              value={benchmarkSuite}
              onChange={(e) => setBenchmarkSuite(e.target.value as "v1" | "v2")}
              className="rounded border px-2 py-1 font-mono text-sm"
              style={{ backgroundColor: "var(--pt-bg)", borderColor: "var(--pt-border)" }}
              aria-label="Benchmark Suite Version"
            >
              <option value="v2">Benchmark v2 (101 cases + Ablation)</option>
              <option value="v1">Benchmark v1 (16 quick cases)</option>
            </select>
            <input
              type="number"
              value={benchmarkSeed}
              onChange={(e) => setBenchmarkSeed(Number(e.target.value) || 42)}
              className="w-24 rounded border px-2 py-1 font-mono text-sm"
              style={{ backgroundColor: "var(--pt-bg)", borderColor: "var(--pt-border)" }}
              aria-label="Benchmark Seed"
            />
            <button
              type="button"
              onClick={() => runBenchMut.mutate()}
              disabled={runBenchMut.isPending}
              className="inline-flex items-center gap-1.5 rounded bg-emerald-600 px-3 py-1.5 text-sm font-semibold text-white hover:bg-emerald-700 disabled:opacity-50"
            >
              <Play size={15} /> {runBenchMut.isPending ? "Running..." : "Run Benchmark Suite"}
            </button>
          </div>
        }
      >
        {latestBench ? (
          <div className="space-y-4">
            {latestBench.summary.suite_version === "v2" ? (
              <div className="space-y-4 text-sm">
                <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
                  <div className="rounded border p-3" style={{ backgroundColor: "var(--pt-bg)", borderColor: "var(--pt-border)" }}>
                    <div style={{ color: "var(--pt-text-muted)" }}>Run / Total Cases</div>
                    <div className="mt-1 font-mono font-bold">{latestBench.benchmark_key}</div>
                    <div className="text-xs font-mono" style={{ color: "var(--pt-text-muted)" }}>
                      {String(latestBench.summary.cases_evaluated)} cases ·{" "}
                      {String((latestBench.summary.operational_performance as any)?.wall_time_seconds ?? "—")}s wall
                    </div>
                  </div>
                  <div className="rounded border p-3" style={{ backgroundColor: "var(--pt-bg)", borderColor: "var(--pt-border)" }}>
                    <div style={{ color: "var(--pt-text-muted)" }}>Held-Out Generalization Recall / FPR</div>
                    <div className="mt-1 font-mono text-lg font-bold text-emerald-400">
                      {String((latestBench.summary.splits as any)?.held_out_test?.recall ?? "—")} /{" "}
                      {String((latestBench.summary.splits as any)?.held_out_test?.fpr ?? "—")}
                    </div>
                    <div className="text-xs font-mono" style={{ color: "var(--pt-text-muted)" }}>
                      Top-1 RCA: {String((latestBench.summary.splits as any)?.held_out_test?.top_1_accuracy ?? "—")}
                    </div>
                  </div>
                  <div className="rounded border p-3" style={{ backgroundColor: "var(--pt-bg)", borderColor: "var(--pt-border)" }}>
                    <div style={{ color: "var(--pt-text-muted)" }}>Combined Multi-Signal F1</div>
                    <div className="mt-1 font-mono text-lg font-bold">
                      {String((latestBench.summary.detection_strategies as any)?.combined_multisignal?.f1_score ?? "—")}
                    </div>
                    <div className="text-xs font-mono" style={{ color: "var(--pt-text-muted)" }}>
                      Static F1: {String((latestBench.summary.detection_strategies as any)?.static_threshold?.f1_score ?? "—")} (FPR{" "}
                      {String((latestBench.summary.detection_strategies as any)?.static_threshold?.false_positive_rate ?? "—")})
                    </div>
                  </div>
                  <div className="rounded border p-3" style={{ backgroundColor: "var(--pt-bg)", borderColor: "var(--pt-border)" }}>
                    <div style={{ color: "var(--pt-text-muted)" }}>SQLite WAL / Mem Microbench</div>
                    <div className="mt-1 font-mono font-bold">
                      {String((latestBench.summary.operational_performance as any)?.file_wal_sqlite_ingest_spans_per_sec ?? "—")} sp/s
                    </div>
                    <div className="text-xs font-mono" style={{ color: "var(--pt-text-muted)" }}>
                      Detector: {String((latestBench.summary.operational_performance as any)?.detector_latency_ms_mean ?? "—")} ms avg
                    </div>
                  </div>
                </div>

                <div className="grid gap-4 lg:grid-cols-2">
                  <div className="overflow-x-auto rounded border p-3" style={{ backgroundColor: "var(--pt-bg)", borderColor: "var(--pt-border)" }}>
                    <div className="mb-2 font-semibold">Detection Strategy Comparison (101 Runs)</div>
                    <table className="w-full text-left font-mono text-xs">
                      <thead>
                        <tr className="border-b" style={{ borderColor: "var(--pt-border)", color: "var(--pt-text-muted)" }}>
                          <th className="py-1.5 pr-2">Strategy</th>
                          <th className="py-1.5 pr-2">Precision</th>
                          <th className="py-1.5 pr-2">Recall</th>
                          <th className="py-1.5 pr-2">F1</th>
                          <th className="py-1.5">FPR</th>
                        </tr>
                      </thead>
                      <tbody>
                        {Object.entries((latestBench.summary.detection_strategies as Record<string, any>) ?? {}).map(
                          ([name, st]) => (
                            <tr key={name} className="border-b last:border-b-0" style={{ borderColor: "var(--pt-border)" }}>
                              <td className="py-1.5 pr-2 font-semibold">{name}</td>
                              <td className="py-1.5 pr-2">{st.precision}</td>
                              <td className="py-1.5 pr-2">{st.recall}</td>
                              <td className="py-1.5 pr-2">{st.f1_score}</td>
                              <td className="py-1.5">{st.false_positive_rate}</td>
                            </tr>
                          )
                        )}
                      </tbody>
                    </table>
                  </div>

                  <div className="overflow-x-auto rounded border p-3" style={{ backgroundColor: "var(--pt-bg)", borderColor: "var(--pt-border)" }}>
                    <div className="mb-2 font-semibold">Progressive RCA Ablation (`held_out_test`)</div>
                    <table className="w-full text-left font-mono text-xs">
                      <thead>
                        <tr className="border-b" style={{ borderColor: "var(--pt-border)", color: "var(--pt-text-muted)" }}>
                          <th className="py-1.5 pr-2">Tier</th>
                          <th className="py-1.5 pr-2">Top-1</th>
                          <th className="py-1.5 pr-2">Top-3</th>
                          <th className="py-1.5 pr-2">MRR</th>
                          <th className="py-1.5">Process Attr</th>
                        </tr>
                      </thead>
                      <tbody>
                        {Object.entries((latestBench.summary.rca_ablation as Record<string, any>) ?? {}).map(
                          ([tier, ab]) => (
                            <tr key={tier} className="border-b last:border-b-0" style={{ borderColor: "var(--pt-border)" }}>
                              <td className="py-1.5 pr-2 font-semibold">{tier}</td>
                              <td className="py-1.5 pr-2">{ab.top_1_accuracy}</td>
                              <td className="py-1.5 pr-2">{ab.top_3_accuracy}</td>
                              <td className="py-1.5 pr-2">{ab.mrr}</td>
                              <td className="py-1.5">{ab.process_attribution_accuracy}</td>
                            </tr>
                          )
                        )}
                      </tbody>
                    </table>
                  </div>
                </div>
              </div>
            ) : (
              <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5 text-sm">
                <div className="rounded border p-3" style={{ backgroundColor: "var(--pt-bg)", borderColor: "var(--pt-border)" }}>
                  <div style={{ color: "var(--pt-text-muted)" }}>Run / Seed</div>
                  <div className="mt-1 font-mono font-bold">{latestBench.benchmark_key}</div>
                  <div className="text-xs font-mono" style={{ color: "var(--pt-text-muted)" }}>
                    Seed {latestBench.seed} · {formatTime(latestBench.created_at)}
                  </div>
                </div>
                <div className="rounded border p-3" style={{ backgroundColor: "var(--pt-bg)", borderColor: "var(--pt-border)" }}>
                  <div style={{ color: "var(--pt-text-muted)" }}>Detection F1 (EWMA)</div>
                  <div className="mt-1 font-mono text-lg font-bold text-emerald-400">
                    {String((latestBench.summary.detection as any)?.statistical_ewma?.f1_score ?? "—")}
                  </div>
                  <div className="text-xs font-mono" style={{ color: "var(--pt-text-muted)" }}>
                    Static F1: {String((latestBench.summary.detection as any)?.static_threshold_baseline?.f1_score ?? "—")}
                  </div>
                </div>
                <div className="rounded border p-3" style={{ backgroundColor: "var(--pt-bg)", borderColor: "var(--pt-border)" }}>
                  <div style={{ color: "var(--pt-text-muted)" }}>Top-1 / Top-3 RCA</div>
                  <div className="mt-1 font-mono text-lg font-bold">
                    {String((latestBench.summary.root_cause_ranking as any)?.top_1_accuracy ?? "—")} /{" "}
                    {String((latestBench.summary.root_cause_ranking as any)?.top_3_accuracy ?? "—")}
                  </div>
                  <div className="text-xs font-mono" style={{ color: "var(--pt-text-muted)" }}>
                    MRR {String((latestBench.summary.root_cause_ranking as any)?.mean_reciprocal_rank ?? "—")}
                  </div>
                </div>
                <div className="rounded border p-3" style={{ backgroundColor: "var(--pt-bg)", borderColor: "var(--pt-border)" }}>
                  <div style={{ color: "var(--pt-text-muted)" }}>Compound Top-1 / Top-3</div>
                  <div className="mt-1 font-mono text-lg font-bold">
                    {String((latestBench.summary.root_cause_ranking as any)?.compound_top_1_accuracy ?? "—")} /{" "}
                    {String((latestBench.summary.root_cause_ranking as any)?.compound_top_3_accuracy ?? "—")}
                  </div>
                </div>
                <div className="rounded border p-3" style={{ backgroundColor: "var(--pt-bg)", borderColor: "var(--pt-border)" }}>
                  <div style={{ color: "var(--pt-text-muted)" }}>Impact Recall &amp; Recovery</div>
                  <div className="mt-1 font-mono text-lg font-bold">
                    {String((latestBench.summary.business_impact as any)?.affected_process_recall ?? "—")} ·{" "}
                    {String((latestBench.summary.recovery_validation as any)?.checks_passed ?? 0)}/
                    {String((latestBench.summary.recovery_validation as any)?.checks_total ?? 0)}
                  </div>
                </div>
              </div>
            )}

            <pre className="max-h-72 overflow-auto rounded border p-3 font-mono text-xs" style={{ backgroundColor: "var(--pt-bg)", borderColor: "var(--pt-border)" }}>
              {latestBench.report_markdown}
            </pre>
          </div>
        ) : (
          <div className="py-6 text-center text-sm" style={{ color: "var(--pt-text-muted)" }}>
            Click &ldquo;Run Benchmark Suite&rdquo; to execute the isolated multi-scenario benchmark evaluation.
          </div>
        )}
      </Panel>
    </div>
  );
}
