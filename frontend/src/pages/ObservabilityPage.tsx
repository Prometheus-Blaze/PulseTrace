import { useQuery } from "@tanstack/react-query";
import { Activity, FileText, Gauge } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { DataTable, type DataTableColumn } from "../components/DataTable";
import { ErrorBanner, KpiCard, PageHeader, Panel, StatusBadge, formatTime } from "../components/ui";
import {
  API_BASE,
  api,
  getStoredToken,
  type OtlpLogRecordItem,
  type OtlpMetricSampleItem,
  type ServiceMetricSummary,
  type SpanItem,
  type TelemetryMetricsResponse,
  type TelemetryTimeseriesBucket,
} from "../lib/api";

function TimeseriesChart({
  buckets,
  metric,
  title,
  unit,
  color,
}: {
  buckets: TelemetryTimeseriesBucket[];
  metric: "p95_ms" | "p50_ms" | "request_count" | "error_count";
  title: string;
  unit: string;
  color: string;
}) {
  const width = 560;
  const height = 180;
  const padLeft = 42;
  const padRight = 18;
  const padTop = 18;
  const padBottom = 28;
  const values = buckets.map((b) => Number(b[metric] ?? 0));
  const maxVal = Math.max(...values, 1);
  const innerW = width - padLeft - padRight;
  const innerH = height - padTop - padBottom;

  const points = buckets
    .map((b, idx) => {
      const x =
        buckets.length === 1
          ? padLeft + innerW / 2
          : padLeft + (idx / Math.max(buckets.length - 1, 1)) * innerW;
      const y = height - padBottom - (Number(b[metric] ?? 0) / maxVal) * innerH;
      return `${x},${y}`;
    })
    .join(" ");

  return (
    <div className="pt-subcard p-3.5">
      <div className="mb-2 flex flex-wrap items-baseline justify-between gap-2 text-[13.5px]">
        <span className="font-semibold">{title}</span>
        <span className="font-mono text-[12px] tabular-nums" style={{ color: "var(--pt-text-muted)" }}>
          max: {maxVal.toFixed(1)} {unit} · {buckets.length} buckets
        </span>
      </div>
      {buckets.length === 0 ? (
        <div
          className="flex h-44 items-center justify-center text-[13px]"
          style={{ color: "var(--pt-text-muted)" }}
        >
          No telemetry spans recorded in selected window.
        </div>
      ) : (
        <svg
          viewBox={`0 0 ${width} ${height}`}
          className="block h-44 w-full"
          role="img"
          aria-label={`${title} time-series chart in ${unit}`}
        >
          {[0, 0.5, 1].map((frac) => {
            const y = height - padBottom - frac * innerH;
            return (
              <g key={frac}>
                <line
                  x1={padLeft}
                  y1={y}
                  x2={width - padRight}
                  y2={y}
                  stroke="currentColor"
                  strokeOpacity={frac === 0 ? 0.35 : 0.14}
                  strokeDasharray={frac === 0 ? undefined : "4 4"}
                />
                <text
                  x={padLeft - 8}
                  y={y + 4}
                  textAnchor="end"
                  fontSize="11"
                  fill="currentColor"
                  opacity={0.78}
                >
                  {(maxVal * frac).toFixed(0)}
                </text>
              </g>
            );
          })}
          <polyline fill="none" stroke={color} strokeWidth="2.5" points={points} />
          {buckets.map((b, idx) => {
            const x =
              buckets.length === 1
                ? padLeft + innerW / 2
                : padLeft + (idx / Math.max(buckets.length - 1, 1)) * innerW;
            const y = height - padBottom - (Number(b[metric] ?? 0) / maxVal) * innerH;
            return <circle key={b.timestamp} cx={x} cy={y} r="3.5" fill={color} />;
          })}
          {buckets.length === 1 ? (
            <text
              x={padLeft + innerW / 2}
              y={height - 7}
              textAnchor="middle"
              fontSize="11"
              fill="currentColor"
              opacity={0.78}
            >
              {formatTime(buckets[0].timestamp)}
            </text>
          ) : (
            <>
              <text x={padLeft} y={height - 7} fontSize="11" fill="currentColor" opacity={0.78}>
                {formatTime(buckets[0].timestamp)}
              </text>
              <text x={width - padRight} y={height - 7} textAnchor="end" fontSize="11" fill="currentColor" opacity={0.78}>
                {formatTime(buckets[buckets.length - 1].timestamp)}
              </text>
            </>
          )}
        </svg>
      )}
    </div>
  );
}

export function ObservabilityPage() {
  const [windowMinutes, setWindowMinutes] = useState(15);
  const [serviceFilter, setServiceFilter] = useState<string>("");
  const [activeTab, setActiveTab] = useState<"traces" | "otlp_metrics" | "otlp_logs">("traces");
  const [sseData, setSseData] = useState<TelemetryMetricsResponse | null>(null);
  const [sseConnected, setSseConnected] = useState(false);

  const metricsQuery = useQuery({
    queryKey: ["telemetry-metrics", windowMinutes, serviceFilter],
    queryFn: () => api.telemetryMetrics(windowMinutes, serviceFilter || undefined),
    refetchInterval: 4000,
  });

  const spansQuery = useQuery({
    queryKey: ["recent-spans", serviceFilter],
    queryFn: () => api.recentSpans(serviceFilter || undefined, 100),
    refetchInterval: 5000,
  });

  const otlpMetricsQuery = useQuery({
    queryKey: ["otlp-metrics", windowMinutes, serviceFilter],
    queryFn: () => api.telemetryOtlpMetrics(Math.max(windowMinutes, 60), serviceFilter || undefined),
    refetchInterval: 6000,
  });

  const otlpLogsQuery = useQuery({
    queryKey: ["otlp-logs", windowMinutes, serviceFilter],
    queryFn: () => api.telemetryLogs(Math.max(windowMinutes, 60), serviceFilter || undefined),
    refetchInterval: 6000,
  });

  useEffect(() => {
    if (serviceFilter) {
      setSseConnected(false);
      setSseData(null);
      return;
    }
    const tok = getStoredToken();
    const qs = `window_minutes=${windowMinutes}${tok ? `&token=${encodeURIComponent(tok)}` : ""}`;
    const es = new EventSource(`${API_BASE}/api/v1/telemetry/stream?${qs}`);
    es.onopen = () => setSseConnected(true);
    es.onmessage = (evt) => {
      try {
        const parsed = JSON.parse(evt.data) as { metrics: TelemetryMetricsResponse };
        if (parsed.metrics) setSseData(parsed.metrics);
      } catch {
        // fallback to polling
      }
    };
    es.onerror = () => setSseConnected(false);
    return () => {
      es.close();
      setSseConnected(false);
    };
  }, [windowMinutes, serviceFilter]);

  const metrics = (!serviceFilter && sseData) || metricsQuery.data;
  const services = metrics?.services ?? [];
  const buckets = metrics?.timeseries ?? [];

  const knownServices = useMemo(
    () =>
      Array.from(
        new Set([
          ...services.map((s) => s.service_name),
          ...(otlpMetricsQuery.data ?? []).map((m) => m.service_name),
          ...(otlpLogsQuery.data ?? []).map((l) => l.service_name),
        ])
      ).sort(),
    [services, otlpMetricsQuery.data, otlpLogsQuery.data]
  );

  const serviceCols: DataTableColumn<ServiceMetricSummary>[] = [
    {
      key: "service_name",
      header: "Service",
      minWidth: 185,
      sortValue: (s) => s.service_name,
      render: (s) => <span className="font-mono font-semibold">{s.service_name}</span>,
    },
    {
      key: "status",
      header: "Status",
      minWidth: 130,
      sortValue: (s) => s.status,
      render: (s) => <StatusBadge status={s.status} />,
    },
    {
      key: "span_count",
      header: "Spans",
      align: "right",
      minWidth: 95,
      sortValue: (s) => s.span_count,
      render: (s) => <span className="font-mono tabular-nums">{s.span_count}</span>,
    },
    {
      key: "throughput_rpm",
      header: "Throughput",
      align: "right",
      minWidth: 115,
      sortValue: (s) => s.throughput_rpm,
      render: (s) => <span className="font-mono tabular-nums">{s.throughput_rpm} rpm</span>,
    },
    {
      key: "p50_ms",
      header: "p50",
      align: "right",
      minWidth: 95,
      sortValue: (s) => s.p50_ms,
      render: (s) => <span className="font-mono tabular-nums">{s.p50_ms} ms</span>,
    },
    {
      key: "p95_ms",
      header: "p95",
      align: "right",
      minWidth: 95,
      sortValue: (s) => s.p95_ms,
      render: (s) => <span className="font-mono font-semibold tabular-nums">{s.p95_ms} ms</span>,
    },
    {
      key: "p99_ms",
      header: "p99",
      align: "right",
      minWidth: 95,
      sortValue: (s) => s.p99_ms ?? -1,
      render: (s) => <span className="font-mono tabular-nums">{s.p99_ms ?? "—"}</span>,
    },
    {
      key: "error_rate",
      header: "Error Rate",
      align: "right",
      minWidth: 105,
      sortValue: (s) => s.error_rate,
      render: (s) => (
        <span
          className="font-mono tabular-nums"
          style={{ color: s.error_rate > 0 ? "var(--pt-err)" : undefined }}
        >
          {(s.error_rate * 100).toFixed(1)}%
        </span>
      ),
    },
  ];

  const spanCols: DataTableColumn<SpanItem>[] = [
    {
      key: "started_at",
      header: "Time",
      minWidth: 165,
      sortValue: (sp) => sp.started_at,
      render: (sp) => <span className="font-mono text-[12px]">{formatTime(sp.started_at)}</span>,
    },
    {
      key: "service_name",
      header: "Service",
      minWidth: 165,
      sortValue: (sp) => sp.service_name,
      render: (sp) => <span className="font-mono font-medium">{sp.service_name}</span>,
    },
    {
      key: "operation_name",
      header: "Operation",
      minWidth: 230,
      sortValue: (sp) => sp.operation_name,
      render: (sp) => sp.operation_name,
    },
    {
      key: "duration_ms",
      header: "Duration",
      align: "right",
      minWidth: 105,
      sortValue: (sp) => sp.duration_ms,
      render: (sp) => <span className="font-mono tabular-nums">{sp.duration_ms.toFixed(1)} ms</span>,
    },
    {
      key: "status_code",
      header: "Status",
      minWidth: 110,
      sortValue: (sp) => sp.status_code,
      render: (sp) => <StatusBadge status={sp.status_code} />,
    },
    {
      key: "trace_id",
      header: "Trace ID",
      minWidth: 155,
      render: (sp) => (
        <span className="font-mono text-[12px]" style={{ color: "var(--pt-text-muted)" }}>
          {sp.trace_id.slice(0, 16)}…
        </span>
      ),
    },
  ];

  const metricCols: DataTableColumn<OtlpMetricSampleItem>[] = [
    {
      key: "recorded_at",
      header: "Time",
      minWidth: 165,
      sortValue: (m) => m.recorded_at,
      render: (m) => <span className="font-mono text-[12px]">{formatTime(m.recorded_at)}</span>,
    },
    {
      key: "service_name",
      header: "Service",
      minWidth: 165,
      sortValue: (m) => m.service_name,
      render: (m) => <span className="font-mono font-semibold">{m.service_name}</span>,
    },
    {
      key: "metric_name",
      header: "Metric Name",
      minWidth: 220,
      sortValue: (m) => m.metric_name,
      render: (m) => <span className="font-mono">{m.metric_name}</span>,
    },
    {
      key: "metric_type",
      header: "Type",
      minWidth: 105,
      render: (m) => <span className="font-mono text-[12px] uppercase">{m.metric_type}</span>,
    },
    {
      key: "value",
      header: "Value",
      align: "right",
      minWidth: 115,
      sortValue: (m) => m.value,
      render: (m) => (
        <span className="font-mono font-semibold tabular-nums">
          {m.value} {m.unit !== "1" ? m.unit : ""}
        </span>
      ),
    },
    {
      key: "sample_count",
      header: "Samples",
      align: "right",
      minWidth: 95,
      render: (m) => <span className="font-mono tabular-nums">{m.sample_count ?? "—"}</span>,
    },
    {
      key: "attributes",
      header: "Attributes",
      minWidth: 200,
      render: (m) => (
        <span className="font-mono text-[12px]" style={{ color: "var(--pt-text-muted)" }}>
          {JSON.stringify(m.attributes)}
        </span>
      ),
    },
  ];

  const logCols: DataTableColumn<OtlpLogRecordItem>[] = [
    {
      key: "observed_at",
      header: "Observed",
      minWidth: 165,
      sortValue: (lg) => lg.observed_at,
      render: (lg) => <span className="font-mono text-[12px]">{formatTime(lg.observed_at)}</span>,
    },
    {
      key: "service_name",
      header: "Service",
      minWidth: 165,
      sortValue: (lg) => lg.service_name,
      render: (lg) => <span className="font-mono font-semibold">{lg.service_name}</span>,
    },
    {
      key: "severity",
      header: "Severity",
      minWidth: 120,
      sortValue: (lg) => lg.severity_text,
      render: (lg) => (
        <StatusBadge
          status={lg.severity_text === "ERROR" || lg.severity_text === "FATAL" ? "CRITICAL" : "OK"}
        />
      ),
    },
    {
      key: "body",
      header: "Log Body",
      minWidth: 280,
      render: (lg) => lg.body,
    },
    {
      key: "trace_id",
      header: "Trace Correlation",
      minWidth: 155,
      render: (lg) => (
        <span className="font-mono text-[12px]" style={{ color: "var(--pt-text-muted)" }}>
          {lg.trace_id ? `${lg.trace_id.slice(0, 16)}…` : "untraced"}
        </span>
      ),
    },
  ];

  return (
    <div className="space-y-5">
      <PageHeader
        title="Real-Time Observability Explorer"
        subtitle="Unified OpenTelemetry spans, OTLP counters/histograms, trace-correlated logs, and streaming percentiles."
        actions={
          <>
            <StatusBadge status={sseConnected ? "LIVE" : "OPERATIONAL"} />
            <select
              value={serviceFilter}
              onChange={(e) => setServiceFilter(e.target.value)}
              className="pt-select w-auto min-w-[165px]"
              aria-label="Filter by Service"
            >
              <option value="">All Services</option>
              {knownServices.map((s) => (
                <option key={s} value={s}>
                  {s}
                </option>
              ))}
            </select>
            <div className="flex overflow-hidden rounded border" style={{ borderColor: "var(--pt-border)" }}>
              {[5, 15, 60, 240].map((w) => (
                <button
                  key={w}
                  type="button"
                  onClick={() => setWindowMinutes(w)}
                  className="cursor-pointer px-2.5 py-1.5 font-mono text-[12.5px] font-semibold"
                  style={{
                    backgroundColor:
                      windowMinutes === w ? "var(--pt-accent-soft)" : "var(--pt-surface)",
                    color: windowMinutes === w ? "var(--pt-accent)" : "var(--pt-text-secondary)",
                  }}
                >
                  {w >= 60 ? `${w / 60}h` : `${w}m`}
                </button>
              ))}
            </div>
          </>
        }
      />

      <div
        role="tablist"
        aria-label="Observability telemetry signals"
        className="flex flex-wrap gap-2 border-b pb-3"
        style={{ borderColor: "var(--pt-border)" }}
      >
        {[
          { id: "traces" as const, label: `Spans & Service Latency (${metrics?.total_spans ?? 0})`, Icon: Activity },
          { id: "otlp_metrics" as const, label: `OTLP Native Metrics (${(otlpMetricsQuery.data ?? []).length})`, Icon: Gauge },
          { id: "otlp_logs" as const, label: `OTLP Structured Logs (${(otlpLogsQuery.data ?? []).length})`, Icon: FileText },
        ].map(({ id, label, Icon }) => {
          const active = activeTab === id;
          return (
            <button
              key={id}
              type="button"
              role="tab"
              aria-selected={active}
              onClick={() => setActiveTab(id)}
              className="pt-btn pt-btn-sm"
              style={{
                backgroundColor: active ? "var(--pt-accent-soft)" : "var(--pt-surface)",
                borderColor: active ? "var(--pt-accent)" : "var(--pt-border)",
                color: active ? "var(--pt-accent)" : "var(--pt-text)",
              }}
            >
              <Icon size={14} aria-hidden="true" />
              {label}
            </button>
          );
        })}
      </div>

      {metricsQuery.error ? <ErrorBanner message={(metricsQuery.error as Error).message} /> : null}

      {activeTab === "traces" ? (
        <>
          <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
            <KpiCard label="Total Spans" value={metrics?.total_spans ?? 0} />
            <KpiCard label="Throughput" value={`${metrics?.throughput_rpm ?? 0} rpm`} />
            <KpiCard label="p50 Latency" value={`${metrics?.p50_ms ?? 0} ms`} />
            <KpiCard
              label="p95 Latency"
              value={`${metrics?.p95_ms ?? 0} ms`}
              tone={(metrics?.p95_ms ?? 0) > 450 ? "warn" : "neutral"}
            />
            <KpiCard
              label="p99 Latency"
              value={
                metrics?.p99_ms !== null && metrics?.p99_ms !== undefined
                  ? `${metrics.p99_ms} ms`
                  : "—"
              }
            />
            <KpiCard
              label="Error Rate"
              value={`${((metrics?.error_rate ?? 0) * 100).toFixed(1)}%`}
              tone={(metrics?.error_rate ?? 0) > 0 ? "err" : "ok"}
            />
          </div>

          <div className="grid gap-4 lg:grid-cols-2">
            <TimeseriesChart
              buckets={buckets}
              metric="p95_ms"
              title="p95 Request Latency"
              unit="ms"
              color="#38bdf8"
            />
            <TimeseriesChart
              buckets={buckets}
              metric="request_count"
              title="Request Throughput per Bucket"
              unit="req"
              color="#10b981"
            />
          </div>

          <Panel title="Service Telemetry Breakdown" subtitle={`Window: last ${windowMinutes} minutes`}>
            <DataTable
              data={services}
              columns={serviceCols}
              rowKey={(s) => s.service_name}
              searchPlaceholder="Search services..."
              searchText={(s) => `${s.service_name} ${s.status}`}
              pageSize={10}
              defaultSortKey="p95_ms"
              defaultSortDir="desc"
              emptyTitle="No service metrics recorded yet"
              ariaLabel="Service Telemetry Breakdown"
            />
          </Panel>

          <Panel title="Recent Distributed Spans" subtitle="Full document flow — sortable and paginated">
            <DataTable
              data={spansQuery.data ?? []}
              columns={spanCols}
              rowKey={(sp) => `${sp.span_id}-${sp.operation_name}`}
              searchPlaceholder="Filter spans by service, operation, or trace ID..."
              searchText={(sp) => `${sp.service_name} ${sp.operation_name} ${sp.trace_id} ${sp.status_code}`}
              pageSize={15}
              defaultSortKey="started_at"
              defaultSortDir="desc"
              emptyTitle="No spans recorded in selected window"
              ariaLabel="Recent Distributed Spans"
            />
          </Panel>
        </>
      ) : null}

      {activeTab === "otlp_metrics" ? (
        <Panel
          title="Ingested OTLP/HTTP Native Metrics"
          subtitle="Counters, gauges, and histograms exported to /api/v1/telemetry/otlp/v1/metrics"
        >
          <DataTable
            data={otlpMetricsQuery.data ?? []}
            columns={metricCols}
            rowKey={(m) => String(m.id)}
            searchPlaceholder="Search metrics by service or name..."
            searchText={(m) => `${m.service_name} ${m.metric_name} ${m.metric_type}`}
            pageSize={15}
            emptyTitle="No external OTLP metric samples received yet"
            emptyDescription="Run scripts/independent_otel_app.py to stream official OpenTelemetry SDK metrics."
            ariaLabel="OTLP Native Metrics"
          />
        </Panel>
      ) : null}

      {activeTab === "otlp_logs" ? (
        <Panel
          title="Ingested OTLP/HTTP Structured Logs"
          subtitle="Trace-correlated external application logs from /api/v1/telemetry/otlp/v1/logs"
        >
          <DataTable
            data={otlpLogsQuery.data ?? []}
            columns={logCols}
            rowKey={(lg) => String(lg.id)}
            searchPlaceholder="Search logs by service, severity, or message..."
            searchText={(lg) => `${lg.service_name} ${lg.severity_text} ${lg.body} ${lg.trace_id ?? ""}`}
            pageSize={15}
            emptyTitle="No external OTLP logs received yet"
            emptyDescription="Run scripts/independent_otel_app.py to stream official OpenTelemetry SDK logs."
            ariaLabel="OTLP Structured Logs"
          />
        </Panel>
      ) : null}
    </div>
  );
}
