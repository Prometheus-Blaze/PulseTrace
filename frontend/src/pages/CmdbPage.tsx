import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router-dom";
import { EmptyState, ErrorBanner, PageHeader, Panel, StatusBadge } from "../components/ui";
import { api, type ConfigItem } from "../lib/api";

const LAYER_ORDER = ["business", "application", "integration", "data"];

export function CmdbPage() {
  const [selectedKey, setSelectedKey] = useState<string>("payment-service");
  const [windowMinutes, setWindowMinutes] = useState<number>(15);

  const graphQuery = useQuery({ queryKey: ["cmdb-graph"], queryFn: api.cmdbGraph });
  const topoMetricsQuery = useQuery({
    queryKey: ["topo-metrics", windowMinutes],
    queryFn: () => api.topologyMetrics(windowMinutes),
    refetchInterval: 4000,
  });
  const depsQuery = useQuery({
    queryKey: ["cmdb-deps", selectedKey],
    queryFn: () => api.ciDependencies(selectedKey),
    enabled: Boolean(selectedKey),
  });

  const nodes = graphQuery.data?.nodes ?? [];
  const edges = graphQuery.data?.edges ?? [];
  const svcMetrics = topoMetricsQuery.data?.services ?? {};
  const observedEdges = topoMetricsQuery.data?.observed_edges ?? [];
  const openIncidentsBySvc = topoMetricsQuery.data?.open_incidents_by_service ?? {};

  const observedSet = new Map<string, { call_count: number; error_count: number }>();
  for (const oe of observedEdges) {
    observedSet.set(`${oe.source}->${oe.target}`, {
      call_count: oe.call_count,
      error_count: oe.error_count,
    });
  }

  const positions = new Map<string, { x: number; y: number }>();
  const byLayer: Record<string, ConfigItem[]> = {};
  for (const node of nodes) {
    (byLayer[node.layer] ??= []).push(node);
  }
  LAYER_ORDER.forEach((layer, colIdx) => {
    const group = byLayer[layer] ?? [];
    group.forEach((node, rowIdx) => {
      positions.set(node.ci_key, {
        x: 155 + colIdx * 340,
        y: 84 + rowIdx * 94,
      });
    });
  });

  const maxRows = Math.max(...LAYER_ORDER.map((l) => (byLayer[l] ?? []).length), 1);
  const svgHeight = Math.max(460, maxRows * 94 + 90);

  const selectedMetrics = svcMetrics[selectedKey];
  const selectedIncidents = openIncidentsBySvc[selectedKey] ?? [];

  return (
    <div className="space-y-5">
      <PageHeader
        title="Live Service Topology & CMDB"
        subtitle="A live map of which apps and databases talk to each other. Click any box to see what breaks if it slows down."
        actions={
          <div className="flex overflow-hidden rounded border" style={{ borderColor: "var(--pt-border)" }}>
            {[5, 15, 60].map((w) => (
              <button
                key={w}
                type="button"
                onClick={() => setWindowMinutes(w)}
                className="cursor-pointer px-3 py-1.5 font-mono text-[12.5px] font-semibold"
                style={{
                  backgroundColor:
                    windowMinutes === w ? "var(--pt-accent-soft)" : "var(--pt-surface)",
                  color: windowMinutes === w ? "var(--pt-accent)" : "var(--pt-text-secondary)",
                }}
              >
                {w}m
              </button>
            ))}
          </div>
        }
      />

      {graphQuery.error ? <ErrorBanner message={(graphQuery.error as Error).message} /> : null}

      <Panel
        title="Directed Service Topology"
        subtitle={`${nodes.length} CIs · ${edges.length} configured edges · ${observedEdges.length} observed runtime trace paths`}
        actions={
          <div
            className="flex flex-wrap items-center gap-3 text-[12px]"
            style={{ color: "var(--pt-text-muted)" }}
          >
            <span className="inline-flex items-center gap-1.5">
              <span className="inline-block h-0.5 w-4 bg-emerald-500" /> Observed Healthy
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="inline-block h-0.5 w-4 bg-rose-500" /> Observed Errors
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="inline-block h-0.5 w-4 border-t-2 border-dashed border-slate-500" /> Configured Only
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="inline-block h-2.5 w-2.5 rounded-full bg-rose-500" /> Open Incident
            </span>
          </div>
        }
      >
        <div className="pt-scroll-x">
          <svg
            viewBox={`0 0 1340 ${svgHeight}`}
            className="block w-full min-w-[980px]"
            role="img"
            aria-label="Service dependency topology graph"
          >
            <defs>
              <marker id="arrow" markerWidth="8" markerHeight="6" refX="7" refY="3" orient="auto">
                <polygon points="0 0, 8 3, 0 6" fill="#64748b" />
              </marker>
              <marker id="arrow-obs" markerWidth="8" markerHeight="6" refX="7" refY="3" orient="auto">
                <polygon points="0 0, 8 3, 0 6" fill="#10b981" />
              </marker>
              <marker id="arrow-err" markerWidth="8" markerHeight="6" refX="7" refY="3" orient="auto">
                <polygon points="0 0, 8 3, 0 6" fill="#ef4444" />
              </marker>
            </defs>
            {LAYER_ORDER.map((layer, idx) => (
              <text
                key={layer}
                x={155 + idx * 340}
                y={28}
                textAnchor="middle"
                fontSize="14"
                fontWeight="700"
                letterSpacing="1"
                fill="var(--pt-text-secondary)"
              >
                {layer.toUpperCase()}
              </text>
            ))}
            {edges.map((edge) => {
              const src = positions.get(edge.source_ci_key);
              const dst = positions.get(edge.target_ci_key);
              if (!src || !dst) return null;
              const obs = observedSet.get(`${edge.source_ci_key}->${edge.target_ci_key}`);
              const isHighlighted =
                edge.source_ci_key === selectedKey || edge.target_ci_key === selectedKey;
              const stroke = obs
                ? obs.error_count > 0
                  ? "#ef4444"
                  : "#10b981"
                : isHighlighted
                  ? "#38bdf8"
                  : "#64748b";
              const marker = obs
                ? obs.error_count > 0
                  ? "url(#arrow-err)"
                  : "url(#arrow-obs)"
                : "url(#arrow)";
              return (
                <line
                  key={edge.id}
                  x1={src.x + 125}
                  y1={src.y}
                  x2={dst.x - 125}
                  y2={dst.y}
                  stroke={stroke}
                  strokeDasharray={obs ? undefined : "5 4"}
                  strokeOpacity={obs || isHighlighted ? 0.92 : 0.35}
                  strokeWidth={obs || isHighlighted ? 2.4 : 1.25}
                  markerEnd={marker}
                />
              );
            })}
            {nodes.map((node) => {
              const pos = positions.get(node.ci_key);
              if (!pos) return null;
              const selected = node.ci_key === selectedKey;
              const m = svcMetrics[node.ci_key];
              const incs = openIncidentsBySvc[node.ci_key] ?? [];
              let borderStroke = selected ? "var(--pt-accent)" : "var(--pt-border-strong)";
              if (m?.status === "critical" || incs.length > 0) borderStroke = "#ef4444";
              else if (m?.status === "degraded") borderStroke = "#f59e0b";

              return (
                <g
                  key={node.ci_key}
                  transform={`translate(${pos.x - 125}, ${pos.y - 34})`}
                  onClick={() => setSelectedKey(node.ci_key)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter" || e.key === " ") {
                      e.preventDefault();
                      setSelectedKey(node.ci_key);
                    }
                  }}
                  role="button"
                  tabIndex={0}
                  aria-label={`Inspect ${node.ci_key}`}
                  style={{ cursor: "pointer" }}
                >
                  <rect
                    width="250"
                    height="68"
                    rx="6"
                    fill={selected ? "var(--pt-accent-soft)" : "var(--pt-surface-muted)"}
                    stroke={borderStroke}
                    strokeWidth={selected || m?.status === "critical" || incs.length > 0 ? 2.5 : 1.25}
                  />
                  <text x="14" y="27" fontSize="14.5" fontWeight="700" fill="var(--pt-text)">
                    {node.ci_key}
                  </text>
                  <text x="14" y="49" fontSize="12.5" fill="var(--pt-text-muted)">
                    {m
                      ? `p95 ${m.p95_ms}ms · err ${(m.error_rate * 100).toFixed(0)}%`
                      : `${node.ci_type} · ${node.criticality}`}
                  </text>
                  {incs.length > 0 ? <circle cx="234" cy="16" r="6" fill="#ef4444" /> : null}
                </g>
              );
            })}
          </svg>
        </div>
      </Panel>

      {depsQuery.data ? (
        <div className="grid gap-4 md:grid-cols-3">
          <Panel title={`Node Inspector: ${depsQuery.data.item.ci_key}`} subtitle="Live telemetry & open incidents">
            <div className="space-y-2.5 text-[13.5px]">
              <div className="flex items-center justify-between gap-2">
                <span style={{ color: "var(--pt-text-muted)" }}>Observed Status</span>
                <StatusBadge status={selectedMetrics?.status ?? depsQuery.data.item.status} />
              </div>
              <div className="flex justify-between font-mono tabular-nums">
                <span style={{ color: "var(--pt-text-muted)" }}>Throughput</span>
                <span>{selectedMetrics ? `${selectedMetrics.throughput_rpm} rpm` : "No recent spans"}</span>
              </div>
              <div className="flex justify-between font-mono tabular-nums">
                <span style={{ color: "var(--pt-text-muted)" }}>p50 / p95</span>
                <span>{selectedMetrics ? `${selectedMetrics.p50_ms} / ${selectedMetrics.p95_ms} ms` : "—"}</span>
              </div>
              <div className="flex justify-between font-mono tabular-nums">
                <span style={{ color: "var(--pt-text-muted)" }}>Error Rate</span>
                <span>{selectedMetrics ? `${(selectedMetrics.error_rate * 100).toFixed(1)}%` : "—"}</span>
              </div>
              {selectedIncidents.length > 0 ? (
                <div className="mt-2 space-y-1.5 border-t pt-2.5" style={{ borderColor: "var(--pt-border)" }}>
                  <div className="text-[12.5px] font-bold" style={{ color: "var(--pt-err)" }}>
                    Open Incidents
                  </div>
                  {selectedIncidents.map((inc) => (
                    <Link
                      key={inc.incident_key}
                      to={`/incidents?key=${encodeURIComponent(inc.incident_key)}`}
                      className="block font-mono text-[12.5px] hover:underline"
                      style={{ color: "var(--pt-accent)" }}
                    >
                      {inc.incident_key}: {inc.title}
                    </Link>
                  ))}
                </div>
              ) : null}
            </div>
          </Panel>

          <Panel
            title={`Upstream Impact (${depsQuery.data.upstream.length})`}
            subtitle="Apps that call this one (they feel the pain if it slows down)"
          >
            {depsQuery.data.upstream.length === 0 ? (
              <EmptyState title="Root node" description="No upstream callers recorded." />
            ) : (
              <ul className="space-y-1.5">
                {depsQuery.data.upstream.map((u) => (
                  <li key={u.ci_key}>
                    <button
                      type="button"
                      onClick={() => setSelectedKey(u.ci_key)}
                      className="pt-subcard flex w-full cursor-pointer items-center justify-between gap-2 px-3 py-2 text-[13px] transition-colors hover:border-sky-500"
                    >
                      <span className="font-mono font-semibold">{u.ci_key}</span>
                      <StatusBadge status={svcMetrics[u.ci_key]?.status ?? u.criticality} />
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </Panel>

          <Panel
            title={`Downstream Dependencies (${depsQuery.data.downstream.length})`}
            subtitle="Other apps or databases this one needs in order to work"
          >
            {depsQuery.data.downstream.length === 0 ? (
              <EmptyState title="Leaf node" description="No downstream dependencies recorded." />
            ) : (
              <ul className="space-y-1.5">
                {depsQuery.data.downstream.map((d) => (
                  <li key={d.ci_key}>
                    <button
                      type="button"
                      onClick={() => setSelectedKey(d.ci_key)}
                      className="pt-subcard flex w-full cursor-pointer items-center justify-between gap-2 px-3 py-2 text-[13px] transition-colors hover:border-sky-500"
                    >
                      <span className="font-mono font-semibold">{d.ci_key}</span>
                      <StatusBadge status={svcMetrics[d.ci_key]?.status ?? d.criticality} />
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </Panel>
        </div>
      ) : null}
    </div>
  );
}
