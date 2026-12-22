import { useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { ErrorBanner, Panel, StatusBadge, formatTime } from "../components/ui";
import {
  API_BASE,
  api,
  getStoredToken,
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
  const width = 520;
  const height = 160;
  const pad = 28;
  const values = buckets.map((b) => Number(b[metric] ?? 0));
  const maxVal = Math.max(...values, 1);

  const points = buckets
    .map((b, idx) => {
      const x =
        buckets.length === 1
          ? width / 2
          : pad + (idx / Math.max(buckets.length - 1, 1)) * (width - pad * 2);
      const y = height - pad - (Number(b[metric] ?? 0) / maxVal) * (height - pad * 2);
      return `${x},${y}`;
    })
    .join(" ");

  return (
    <div
      className="rounded border p-3"
      style={{ backgroundColor: "var(--pt-bg)", borderColor: "var(--pt-border)" }}
    >
      <div className="mb-2 flex items-baseline justify-between text-sm">
        <span className="font-semibold">{title}</span>
        <span className="font-mono text-xs" style={{ color: "var(--pt-text-muted)" }}>
          max: {maxVal.toFixed(1)} {unit} · {buckets.length} buckets
        </span>
      </div>
      {buckets.length === 0 ? (
        <div
          className="flex h-36 items-center justify-center text-sm"
          style={{ color: "var(--pt-text-muted)" }}
        >
          No telemetry spans recorded in selected window.
        </div>
      ) : (
        <svg viewBox={`0 0 ${width} ${height}`} className="h-44 w-full">
          <line x1={pad} y1={height - pad} x2={width - pad} y2={height - pad} stroke="currentColor" opacity={0.2} />
          <line x1={pad} y1={pad} x2={pad} y2={height - pad} stroke="currentColor" opacity={0.2} />
          <text x={4} y={pad + 5} fontSize="14" fill="currentColor" opacity={0.75}>
            {maxVal.toFixed(0)}
          </text>
          <text x={4} y={height - pad} fontSize="14" fill="currentColor" opacity={0.75}>
            0
          </text>
          <polyline fill="none" stroke={color} strokeWidth="2.5" points={points} />
          {buckets.map((b, idx) => {
            const x =
              buckets.length === 1
                ? width / 2
                : pad + (idx / Math.max(buckets.length - 1, 1)) * (width - pad * 2);
            const y = height - pad - (Number(b[metric] ?? 0) / maxVal) * (height - pad * 2);
            return <circle key={b.timestamp} cx={x} cy={y} r="3.5" fill={color} />;
          })}
          {buckets.length > 0 ? (
            <>
              <text x={pad} y={height - 6} fontSize="13" fill="currentColor" opacity={0.75}>
                {formatTime(buckets[0].timestamp)}
              </text>
              <text x={width - pad} y={height - 6} textAnchor="end" fontSize="13" fill="currentColor" opacity={0.75}>
                {formatTime(buckets[buckets.length - 1].timestamp)}
              </text>
            </>
          ) : null}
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
    queryFn: () => api.recentSpans(serviceFilter || undefined, 40),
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
    return () => es.close();
  }, [windowMinutes, serviceFilter]);

  const metrics = (!serviceFilter && sseData) || metricsQuery.data;
  const services = metrics?.services ?? [];
  const buckets = metrics?.timeseries ?? [];
  const knownServices = Array.from(
    new Set([
      ...services.map((s) => s.service_name),
      ...(otlpMetricsQuery.data ?? []).map((m) => m.service_name),
      ...(otlpLogsQuery.data ?? []).map((l) => l.service_name),
    ])
  ).sort();

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-3xl font-bold font-semibold tracking-tight">
            Real-Time Observability Explorer
          </h1>
          <p className="mt-0.5 text-base" style={{ color: "var(--pt-text-muted)" }}>
            Unified OpenTelemetry spans, OTLP counters/histograms, trace-correlated logs, and streaming percentiles.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2 text-sm">
          <StatusBadge status={sseConnected ? "LIVE" : "OPERATIONAL"} />
          <select
            value={serviceFilter}
            onChange={(e) => setServiceFilter(e.target.value)}
            className="rounded border px-2.5 py-1.5 text-sm"
            style={{ backgroundColor: "var(--pt-surface)", borderColor: "var(--pt-border)" }}
            aria-label="Filter by Service"
          >
            <option value="">All Services</option>
            {knownServices.map((s) => (
              <option key={s} value={s}>
                {s}
              </option>
            ))}
          </select>
          {[5, 15, 60, 240].map((w) => (
            <button
              key={w}
              type="button"
              onClick={() => setWindowMinutes(w)}
              className="rounded border px-2.5 py-1.5 font-mono text-sm"
              style={{
                borderColor: windowMinutes === w ? "var(--pt-accent)" : "var(--pt-border)",
                backgroundColor: windowMinutes === w ? "var(--pt-accent-soft)" : "var(--pt-surface)",
              }}
            >
              {w >= 60 ? `${w / 60}h` : `${w}m`}
            </button>
          ))}
        </div>
      </div>

      <div className="flex flex-wrap gap-2 border-b pb-3" style={{ borderColor: "var(--pt-border)" }}>
        {[
          { id: "traces" as const, label: `Spans & Service Latency (${metrics?.total_spans ?? 0})` },
          { id: "otlp_metrics" as const, label: `OTLP Native Metrics (${(otlpMetricsQuery.data ?? []).length})` },
          { id: "otlp_logs" as const, label: `OTLP Structured Logs (${(otlpLogsQuery.data ?? []).length})` },
        ].map((tab) => (
          <button
            key={tab.id}
            type="button"
            onClick={() => setActiveTab(tab.id)}
            className="rounded border px-3 py-1.5 text-sm font-semibold"
            style={{
              borderColor: activeTab === tab.id ? "var(--pt-accent)" : "var(--pt-border)",
              backgroundColor: activeTab === tab.id ? "var(--pt-accent-soft)" : "var(--pt-surface)",
            }}
          >
            {tab.label}
          </button>
        ))}
      </div>

      {metricsQuery.error ? <ErrorBanner message={(metricsQuery.error as Error).message} /> : null}

      {activeTab === "traces" ? (
        <>
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-6">
            {[
              { label: "Total Spans", value: metrics?.total_spans ?? 0 },
              { label: "Throughput", value: `${metrics?.throughput_rpm ?? 0} rpm` },
              { label: "p50 Latency", value: `${metrics?.p50_ms ?? 0} ms` },
              { label: "p95 Latency", value: `${metrics?.p95_ms ?? 0} ms` },
              {
                label: "p99 Latency",
                value:
                  metrics?.p99_ms !== null && metrics?.p99_ms !== undefined
                    ? `${metrics.p99_ms} ms`
                    : "—",
              },
              { label: "Error Rate", value: `${((metrics?.error_rate ?? 0) * 100).toFixed(1)}%` },
            ].map((kpi) => (
              <div
                key={kpi.label}
                className="rounded-md border px-3 py-2.5"
                style={{ backgroundColor: "var(--pt-surface)", borderColor: "var(--pt-border)" }}
              >
                <div className="text-sm uppercase" style={{ color: "var(--pt-text-muted)" }}>
                  {kpi.label}
                </div>
                <div className="mt-1 font-mono text-lg font-semibold">{kpi.value}</div>
              </div>
            ))}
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
              title="Request Throughput per Minute Bucket"
              unit="req"
              color="#10b981"
            />
          </div>

          <Panel title="Service Telemetry Breakdown" subtitle={`Window: last ${windowMinutes} minutes`}>
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead>
                  <tr className="border-b" style={{ borderColor: "var(--pt-border)", color: "var(--pt-text-muted)" }}>
                    <th className="py-2 pr-3">Service</th>
                    <th className="py-2 pr-3">Status</th>
                    <th className="py-2 pr-3">Spans</th>
                    <th className="py-2 pr-3">Throughput</th>
                    <th className="py-2 pr-3">p50</th>
                    <th className="py-2 pr-3">p95</th>
                    <th className="py-2 pr-3">p99</th>
                    <th className="py-2">Error Rate</th>
                  </tr>
                </thead>
                <tbody>
                  {services.map((s) => (
                    <tr key={s.service_name} className="border-b last:border-b-0" style={{ borderColor: "var(--pt-border)" }}>
                      <td className="py-2 pr-3 font-mono font-medium">{s.service_name}</td>
                      <td className="py-2 pr-3">
                        <StatusBadge status={s.status} />
                      </td>
                      <td className="py-2 pr-3 font-mono">{s.span_count}</td>
                      <td className="py-2 pr-3 font-mono">{s.throughput_rpm} rpm</td>
                      <td className="py-2 pr-3 font-mono">{s.p50_ms} ms</td>
                      <td className="py-2 pr-3 font-mono">{s.p95_ms} ms</td>
                      <td className="py-2 pr-3 font-mono">{s.p99_ms ?? "—"}</td>
                      <td className="py-2 font-mono">{(s.error_rate * 100).toFixed(1)}%</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Panel>

          <Panel title="Recent Distributed Spans" subtitle="Click service filter above to isolate a component">
            <div className="max-h-72 overflow-y-auto">
              <table className="w-full text-left text-sm">
                <thead>
                  <tr className="border-b" style={{ borderColor: "var(--pt-border)", color: "var(--pt-text-muted)" }}>
                    <th className="py-1.5 pr-3">Time</th>
                    <th className="py-1.5 pr-3">Service</th>
                    <th className="py-1.5 pr-3">Operation</th>
                    <th className="py-1.5 pr-3">Duration</th>
                    <th className="py-1.5 pr-3">Status</th>
                    <th className="py-1.5">Trace ID</th>
                  </tr>
                </thead>
                <tbody>
                  {(spansQuery.data ?? []).map((sp) => (
                    <tr key={sp.span_id} className="border-b last:border-b-0" style={{ borderColor: "var(--pt-border)" }}>
                      <td className="py-1.5 pr-3 font-mono text-xs">{formatTime(sp.started_at)}</td>
                      <td className="py-1.5 pr-3 font-mono">{sp.service_name}</td>
                      <td className="py-1.5 pr-3">{sp.operation_name}</td>
                      <td className="py-1.5 pr-3 font-mono">{sp.duration_ms.toFixed(1)} ms</td>
                      <td className="py-1.5 pr-3">
                        <StatusBadge status={sp.status_code} />
                      </td>
                      <td className="py-1.5 font-mono text-xs">{sp.trace_id.slice(0, 16)}…</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Panel>
        </>
      ) : null}

      {activeTab === "otlp_metrics" ? (
        <Panel
          title="Ingested OTLP/HTTP Native Metrics"
          subtitle="Counters, gauges, and histograms exported to /api/v1/telemetry/otlp/v1/metrics"
        >
          {(otlpMetricsQuery.data ?? []).length === 0 ? (
            <div className="py-6 text-center text-sm" style={{ color: "var(--pt-text-muted)" }}>
              No external OTLP metric samples received yet. Run scripts/independent_otel_app.py to stream SDK metrics.
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead>
                  <tr className="border-b" style={{ borderColor: "var(--pt-border)", color: "var(--pt-text-muted)" }}>
                    <th className="py-2 pr-3">Time</th>
                    <th className="py-2 pr-3">Service</th>
                    <th className="py-2 pr-3">Metric Name</th>
                    <th className="py-2 pr-3">Type</th>
                    <th className="py-2 pr-3">Value</th>
                    <th className="py-2 pr-3">Samples</th>
                    <th className="py-2">Attributes</th>
                  </tr>
                </thead>
                <tbody>
                  {(otlpMetricsQuery.data ?? []).map((m) => (
                    <tr key={m.id} className="border-b last:border-b-0" style={{ borderColor: "var(--pt-border)" }}>
                      <td className="py-1.5 pr-3 font-mono text-xs">{formatTime(m.recorded_at)}</td>
                      <td className="py-1.5 pr-3 font-mono font-medium">{m.service_name}</td>
                      <td className="py-1.5 pr-3 font-mono">{m.metric_name}</td>
                      <td className="py-1.5 pr-3 font-mono text-xs uppercase">{m.metric_type}</td>
                      <td className="py-1.5 pr-3 font-mono font-semibold">
                        {m.value} {m.unit !== "1" ? m.unit : ""}
                      </td>
                      <td className="py-1.5 pr-3 font-mono">{m.sample_count ?? "—"}</td>
                      <td className="py-1.5 font-mono text-xs" style={{ color: "var(--pt-text-muted)" }}>
                        {JSON.stringify(m.attributes)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Panel>
      ) : null}

      {activeTab === "otlp_logs" ? (
        <Panel
          title="Ingested OTLP/HTTP Structured Logs"
          subtitle="Trace-correlated external application logs from /api/v1/telemetry/otlp/v1/logs"
        >
          {(otlpLogsQuery.data ?? []).length === 0 ? (
            <div className="py-6 text-center text-sm" style={{ color: "var(--pt-text-muted)" }}>
              No external OTLP logs received yet. Run scripts/independent_otel_app.py to stream SDK logs.
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead>
                  <tr className="border-b" style={{ borderColor: "var(--pt-border)", color: "var(--pt-text-muted)" }}>
                    <th className="py-2 pr-3">Observed</th>
                    <th className="py-2 pr-3">Service</th>
                    <th className="py-2 pr-3">Severity</th>
                    <th className="py-2 pr-3">Body</th>
                    <th className="py-2">Trace / Span Correlation</th>
                  </tr>
                </thead>
                <tbody>
                  {(otlpLogsQuery.data ?? []).map((lg) => (
                    <tr key={lg.id} className="border-b last:border-b-0" style={{ borderColor: "var(--pt-border)" }}>
                      <td className="py-1.5 pr-3 font-mono text-xs">{formatTime(lg.observed_at)}</td>
                      <td className="py-1.5 pr-3 font-mono font-medium">{lg.service_name}</td>
                      <td className="py-1.5 pr-3">
                        <StatusBadge status={lg.severity_text === "ERROR" || lg.severity_text === "FATAL" ? "CRITICAL" : "OK"} />
                      </td>
                      <td className="py-1.5 pr-3">{lg.body}</td>
                      <td className="py-1.5 font-mono text-xs" style={{ color: "var(--pt-text-muted)" }}>
                        {lg.trace_id ? `${lg.trace_id.slice(0, 16)}…` : "untraced"}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Panel>
      ) : null}
    </div>
  );
}
