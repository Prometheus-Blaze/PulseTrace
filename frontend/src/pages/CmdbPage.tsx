import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { ErrorBanner, Panel, StatusBadge } from "../components/ui";
import { api, type ConfigItem } from "../lib/api";

const LAYER_ORDER = ["business", "application", "integration", "data"];

export function CmdbPage() {
  const [selectedKey, setSelectedKey] = useState<string>("api-gateway");
  const graphQuery = useQuery({ queryKey: ["cmdb-graph"], queryFn: api.cmdbGraph });
  const depsQuery = useQuery({
    queryKey: ["cmdb-deps", selectedKey],
    queryFn: () => api.ciDependencies(selectedKey),
    enabled: Boolean(selectedKey),
  });

  const nodes = graphQuery.data?.nodes ?? [];
  const edges = graphQuery.data?.edges ?? [];

  const positions = new Map<string, { x: number; y: number }>();
  const byLayer: Record<string, ConfigItem[]> = {};
  for (const node of nodes) {
    (byLayer[node.layer] ??= []).push(node);
  }
  LAYER_ORDER.forEach((layer, colIdx) => {
    const group = byLayer[layer] ?? [];
    group.forEach((node, rowIdx) => {
      positions.set(node.ci_key, {
        x: 110 + colIdx * 235,
        y: 55 + rowIdx * 76,
      });
    });
  });

  const maxRows = Math.max(...LAYER_ORDER.map((l) => (byLayer[l] ?? []).length), 1);
  const svgHeight = Math.max(360, maxRows * 76 + 80);

  return (
    <div className="space-y-5">
      <div>
        <h1 className="text-lg font-semibold tracking-tight">Service CMDB &amp; Dependency Graph</h1>
        <p className="text-xs" style={{ color: "var(--pt-text-muted)" }}>
          Click any configuration item to compute transitive upstream business impact and downstream technical dependencies.
        </p>
      </div>

      {graphQuery.error ? <ErrorBanner message={(graphQuery.error as Error).message} /> : null}

      <Panel
        title="Directed Architecture Graph"
        subtitle={`${nodes.length} configuration items · ${edges.length} typed dependency edges`}
      >
        <div className="overflow-x-auto">
          <svg width="960" height={svgHeight} className="block">
            <defs>
              <marker id="arrow" markerWidth="8" markerHeight="6" refX="7" refY="3" orient="auto">
                <polygon points="0 0, 8 3, 0 6" fill="#64748b" />
              </marker>
            </defs>
            {LAYER_ORDER.map((layer, idx) => (
              <text
                key={layer}
                x={110 + idx * 235}
                y={22}
                textAnchor="middle"
                fontSize="11"
                fontWeight="600"
                fill="currentColor"
                opacity="0.55"
              >
                {layer.toUpperCase()}
              </text>
            ))}
            {edges.map((edge) => {
              const src = positions.get(edge.source_ci_key);
              const dst = positions.get(edge.target_ci_key);
              if (!src || !dst) return null;
              const isHighlighted =
                edge.source_ci_key === selectedKey || edge.target_ci_key === selectedKey;
              return (
                <line
                  key={edge.id}
                  x1={src.x + 88}
                  y1={src.y}
                  x2={dst.x - 88}
                  y2={dst.y}
                  stroke={isHighlighted ? "#3b82f6" : "#64748b"}
                  strokeOpacity={isHighlighted ? 0.95 : 0.35}
                  strokeWidth={isHighlighted ? 2 : 1}
                  markerEnd="url(#arrow)"
                />
              );
            })}
            {nodes.map((node) => {
              const pos = positions.get(node.ci_key);
              if (!pos) return null;
              const selected = node.ci_key === selectedKey;
              return (
                <g
                  key={node.ci_key}
                  transform={`translate(${pos.x - 88}, ${pos.y - 22})`}
                  onClick={() => setSelectedKey(node.ci_key)}
                  style={{ cursor: "pointer" }}
                >
                  <rect
                    width="176"
                    height="44"
                    rx="5"
                    fill={selected ? "var(--pt-accent-soft)" : "var(--pt-surface-muted)"}
                    stroke={selected ? "var(--pt-accent)" : "var(--pt-border)"}
                    strokeWidth={selected ? 2 : 1}
                  />
                  <text x="10" y="18" fontSize="11" fontWeight="600" fill="var(--pt-text)">
                    {node.ci_key}
                  </text>
                  <text x="10" y="33" fontSize="9.5" fill="var(--pt-text-muted)">
                    {node.ci_type} · {node.criticality}
                  </text>
                </g>
              );
            })}
          </svg>
        </div>
      </Panel>

      {depsQuery.data ? (
        <div className="grid gap-4 md:grid-cols-2">
          <Panel
            title={`Upstream Impact of ${depsQuery.data.item.ci_key}`}
            subtitle="Services and business processes affected if this CI degrades"
          >
            {depsQuery.data.upstream.length === 0 ? (
              <div className="text-xs" style={{ color: "var(--pt-text-muted)" }}>
                Root node — no upstream callers recorded.
              </div>
            ) : (
              <ul className="space-y-1.5 text-xs">
                {depsQuery.data.upstream.map((u) => (
                  <li
                    key={u.ci_key}
                    onClick={() => setSelectedKey(u.ci_key)}
                    className="flex cursor-pointer items-center justify-between rounded border px-3 py-1.5"
                    style={{ backgroundColor: "var(--pt-surface-muted)", borderColor: "var(--pt-border)" }}
                  >
                    <span className="font-mono font-medium">{u.ci_key}</span>
                    <StatusBadge status={u.criticality} />
                  </li>
                ))}
              </ul>
            )}
          </Panel>

          <Panel
            title={`Downstream Dependencies of ${depsQuery.data.item.ci_key}`}
            subtitle="Components this CI depends on to operate"
          >
            {depsQuery.data.downstream.length === 0 ? (
              <div className="text-xs" style={{ color: "var(--pt-text-muted)" }}>
                Leaf node — no downstream dependencies recorded.
              </div>
            ) : (
              <ul className="space-y-1.5 text-xs">
                {depsQuery.data.downstream.map((d) => (
                  <li
                    key={d.ci_key}
                    onClick={() => setSelectedKey(d.ci_key)}
                    className="flex cursor-pointer items-center justify-between rounded border px-3 py-1.5"
                    style={{ backgroundColor: "var(--pt-surface-muted)", borderColor: "var(--pt-border)" }}
                  >
                    <span className="font-mono font-medium">{d.ci_key}</span>
                    <StatusBadge status={d.criticality} />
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
