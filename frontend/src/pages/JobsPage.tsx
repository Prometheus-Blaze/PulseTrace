import { useQuery } from "@tanstack/react-query";
import { ErrorBanner, Panel, StatusBadge, formatTime } from "../components/ui";
import { api } from "../lib/api";

export function JobsPage() {
  const jobsQuery = useQuery({
    queryKey: ["job-runs"],
    queryFn: api.jobRuns,
    refetchInterval: 10000,
  });

  const rows = jobsQuery.data ?? [];

  return (
    <div className="space-y-5">
      <div>
        <h1 className="text-3xl font-bold font-semibold tracking-tight">Scheduled Jobs &amp; Batch History</h1>
        <p className="text-sm" style={{ color: "var(--pt-text-muted)" }}>
          Execution telemetry from Job Scheduler (R2R close sweeps, outbox flush, and inventory reorder scans).
        </p>
      </div>

      {jobsQuery.error ? <ErrorBanner message={(jobsQuery.error as Error).message} /> : null}

      <Panel title="Job Runs" subtitle={`${rows.length} recorded run(s)`}>
        {rows.length === 0 ? (
          <div className="py-6 text-center text-sm" style={{ color: "var(--pt-text-muted)" }}>
            No batch job executions recorded yet. Trigger a job with{" "}
            <code className="font-mono">--group r2r --generate-demo</code>.
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead>
                <tr className="border-b" style={{ borderColor: "var(--pt-border)", color: "var(--pt-text-muted)" }}>
                  <th className="py-2 pr-3 font-medium">Run ID</th>
                  <th className="py-2 pr-3 font-medium">Job Code</th>
                  <th className="py-2 pr-3 font-medium">Status</th>
                  <th className="py-2 pr-3 font-medium">Duration</th>
                  <th className="py-2 pr-3 font-medium">Started</th>
                  <th className="py-2 font-medium">Details / Error</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((r) => (
                  <tr key={r.job_run_id} className="border-b last:border-b-0" style={{ borderColor: "var(--pt-border)" }}>
                    <td className="py-2 pr-3 font-mono font-medium">{r.job_run_id}</td>
                    <td className="py-2 pr-3 font-mono">{r.job_code}</td>
                    <td className="py-2 pr-3">
                      <StatusBadge status={r.status} />
                    </td>
                    <td className="py-2 pr-3 font-mono">
                      {r.duration_ms !== null ? `${r.duration_ms.toFixed(1)} ms` : "—"}
                    </td>
                    <td className="py-2 pr-3 text-xs" style={{ color: "var(--pt-text-muted)" }}>
                      {formatTime(r.started_at)}
                    </td>
                    <td className="py-2 text-xs" style={{ color: "var(--pt-text-muted)" }}>
                      {r.error_message ?? JSON.stringify(r.summary_json)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Panel>
    </div>
  );
}
