import { useQuery } from "@tanstack/react-query";
import { DataTable, type DataTableColumn } from "../components/DataTable";
import { PageHeader, Panel, StatusBadge, formatTime } from "../components/ui";
import { api, type JobRunItem } from "../lib/api";

export function JobsPage() {
  const jobsQuery = useQuery({
    queryKey: ["job-runs"],
    queryFn: api.jobRuns,
    refetchInterval: 10000,
  });

  const rows = jobsQuery.data ?? [];

  const cols: DataTableColumn<JobRunItem>[] = [
    {
      key: "job_run_id",
      header: "Run ID",
      minWidth: 165,
      sortValue: (r) => r.job_run_id,
      render: (r) => <span className="font-mono font-semibold">{r.job_run_id}</span>,
    },
    {
      key: "job_code",
      header: "Job Code",
      minWidth: 185,
      sortValue: (r) => r.job_code,
      render: (r) => <span className="font-mono">{r.job_code}</span>,
    },
    {
      key: "status",
      header: "Status",
      minWidth: 125,
      sortValue: (r) => r.status,
      render: (r) => <StatusBadge status={r.status} />,
    },
    {
      key: "duration_ms",
      header: "Duration",
      align: "right",
      minWidth: 115,
      sortValue: (r) => r.duration_ms ?? -1,
      render: (r) => (
        <span className="font-mono tabular-nums">
          {r.duration_ms !== null ? `${r.duration_ms.toFixed(1)} ms` : "—"}
        </span>
      ),
    },
    {
      key: "started_at",
      header: "Started",
      minWidth: 165,
      sortValue: (r) => r.started_at,
      render: (r) => (
        <span className="font-mono text-[12px]" style={{ color: "var(--pt-text-muted)" }}>
          {formatTime(r.started_at)}
        </span>
      ),
    },
    {
      key: "details",
      header: "Details / Error",
      minWidth: 260,
      render: (r) => (
        <span
          className="block max-w-[340px] truncate font-mono text-[12px]"
          style={{ color: r.error_message ? "var(--pt-err)" : "var(--pt-text-muted)" }}
          title={r.error_message ?? JSON.stringify(r.summary_json)}
        >
          {r.error_message ?? JSON.stringify(r.summary_json)}
        </span>
      ),
    },
  ];

  return (
    <div className="space-y-5">
      <PageHeader
        title="Scheduled Jobs & Batch History"
        subtitle="Execution telemetry from Job Scheduler (R2R close sweeps, outbox flush, and inventory reorder scans)."
      />

      <Panel title="Job Runs" subtitle={`${rows.length} recorded run(s)`}>
        <DataTable
          data={rows}
          columns={cols}
          rowKey={(r) => r.job_run_id}
          searchPlaceholder="Filter runs by ID, job code, or status..."
          searchText={(r) => `${r.job_run_id} ${r.job_code} ${r.status} ${r.error_message ?? ""}`}
          loading={jobsQuery.isLoading}
          error={jobsQuery.error ? (jobsQuery.error as Error).message : null}
          pageSize={15}
          defaultSortKey="started_at"
          defaultSortDir="desc"
          emptyTitle="No batch job executions recorded yet"
          emptyDescription="Trigger a job using the R2R simulator group (--group r2r --generate-demo)."
          ariaLabel="Scheduled job runs"
        />
      </Panel>
    </div>
  );
}
