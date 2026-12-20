import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Cpu, Play, ShieldAlert, Terminal } from "lucide-react";
import { useEffect, useState, type FormEvent } from "react";
import { useSearchParams } from "react-router-dom";
import { ErrorBanner, Panel, StatusBadge, formatTime } from "../components/ui";
import { api } from "../lib/api";

const SAMPLE_QUERIES = [
  "FIND latency anomalies WHERE service = payment-service DURING last 30 minutes GROUP BY service ORDER BY p95_latency DESC LIMIT 10",
  "FIND incidents DURING last 24 hours ORDER BY created_at DESC LIMIT 20",
  "FIND transactions WHERE status != COMPLETED DURING last 60 minutes LIMIT 25",
  "FIND changes DURING last 24 hours LIMIT 20",
  "FIND integrations WHERE status IN (DLQ, FAILED) LIMIT 20",
];

export function PulseQLPage() {
  const qc = useQueryClient();
  const [searchParams] = useSearchParams();
  const initialQuery = searchParams.get("q") || SAMPLE_QUERIES[0];

  const [queryText, setQueryText] = useState(initialQuery);
  const [question, setQuestion] = useState(
    "Investigate payment-service latency anomalies over the last 30 minutes"
  );
  const [error, setError] = useState<string | null>(null);
  const [queryResult, setQueryResult] = useState<Record<string, any> | null>(null);
  const [aiResult, setAiResult] = useState<Record<string, any> | null>(null);

  useEffect(() => {
    const q = searchParams.get("q");
    if (q) setQueryText(q);
  }, [searchParams]);

  const schemaQuery = useQuery({ queryKey: ["pulseql-schema"], queryFn: api.pulseqlSchema });
  const historyQuery = useQuery({
    queryKey: ["pulseql-history"],
    queryFn: api.pulseqlHistory,
    refetchInterval: 8000,
  });
  const proposalsQuery = useQuery({
    queryKey: ["ai-proposals"],
    queryFn: api.aiProposals,
    refetchInterval: 5000,
  });

  const execMut = useMutation({
    mutationFn: () => api.pulseqlExecute({ query_text: queryText }),
    onSuccess: (res) => {
      setError(null);
      setQueryResult(res);
      qc.invalidateQueries({ queryKey: ["pulseql-history"] });
    },
    onError: (e: Error) => setError(e.message),
  });

  const aiMut = useMutation({
    mutationFn: () => api.aiInvestigate(question),
    onSuccess: (res) => {
      setError(null);
      setAiResult(res);
      qc.invalidateQueries({ queryKey: ["pulseql-history"] });
      qc.invalidateQueries({ queryKey: ["ai-proposals"] });
    },
    onError: (e: Error) => setError(e.message),
  });

  const decideMut = useMutation({
    mutationFn: ({ key, decision }: { key: string; decision: "APPROVE" | "REJECT" }) =>
      api.aiDecideProposal(key, decision),
    onSuccess: () => {
      setError(null);
      qc.invalidateQueries({ queryKey: ["ai-proposals"] });
      qc.invalidateQueries({ queryKey: ["faults"] });
    },
    onError: (e: Error) => setError(e.message),
  });

  const handleAiSubmit = (e: FormEvent) => {
    e.preventDefault();
    if (!question.trim()) return;
    aiMut.mutate();
  };

  const pStatus = schemaQuery.data?.provider_status;

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-3xl font-bold tracking-tight">PulseQL Investigation Studio &amp; AI Assistant</h1>
          <p className="mt-0.5 text-base" style={{ color: "var(--pt-text-muted)" }}>
            Closed-allowlist typed query language, parameterized SQL compilation, evidence-first AI assistant, and human-approved remediation.
          </p>
        </div>
        {pStatus ? (
          <div className="flex items-center gap-2 text-xs font-mono">
            <StatusBadge status={pStatus.external_llm_configured ? "LIVE" : "PARTIAL"} />
            <span>
              Mode: {pStatus.mode} ({pStatus.ai_provider}) · Max Depth {pStatus.max_expression_depth} · Row Cap{" "}
              {pStatus.max_rows}
            </span>
          </div>
        ) : null}
      </div>

      {error ? <ErrorBanner message={error} /> : null}

      <div className="grid gap-5 xl:grid-cols-12">
        <div className="space-y-5 xl:col-span-7">
          <Panel
            title="Evidence-First AI Investigation Assistant"
            subtitle="Translates operational questions into PulseQL queries; never executes unvalidated SQL or mutating actions autonomously"
            actions={<Cpu size={18} className="text-sky-400" />}
          >
            <form onSubmit={handleAiSubmit} className="flex flex-wrap gap-2">
              <input
                type="text"
                value={question}
                onChange={(e) => setQuestion(e.target.value)}
                placeholder="Ask an operational question (e.g. Why is payment-service degraded?)..."
                className="min-w-0 flex-1 rounded border px-3 py-2 text-sm"
                style={{ backgroundColor: "var(--pt-bg)", borderColor: "var(--pt-border)" }}
              />
              <button
                type="submit"
                disabled={aiMut.isPending}
                className="rounded bg-sky-600 px-4 py-2 text-sm font-semibold text-white hover:bg-sky-700"
              >
                {aiMut.isPending ? "Investigating..." : "Investigate"}
              </button>
            </form>

            {aiResult ? (
              <div className="mt-4 space-y-3 text-sm">
                <div className="flex flex-wrap items-center gap-2 font-mono text-xs">
                  <StatusBadge status={aiResult.abstained ? "PARTIAL" : "OK"} />
                  <span>ai_mode={String(aiResult.ai_mode)}</span>
                  <span>rows_inspected={String(aiResult.total_rows_inspected)}</span>
                  <span>cost=${String(aiResult.estimated_cost_usd)}</span>
                </div>
                <div className="rounded border p-2.5 text-xs" style={{ borderColor: "var(--pt-border)", color: "var(--pt-text-muted)" }}>
                  {String(aiResult.translator_note)}
                </div>

                {aiResult.abstained ? (
                  <div className="rounded border border-amber-500/40 bg-amber-500/10 p-3 text-amber-300">
                    <strong>Abstention Notice:</strong> {String(aiResult.abstention_reason)}
                  </div>
                ) : (
                  <>
                    {(aiResult.observed_facts ?? []).length > 0 ? (
                      <div>
                        <div className="font-semibold">Observed Facts</div>
                        <ul className="mt-1 list-disc pl-5" style={{ color: "var(--pt-text-muted)" }}>
                          {(aiResult.observed_facts as string[]).map((f) => (
                            <li key={f}>{f}</li>
                          ))}
                        </ul>
                      </div>
                    ) : null}

                    {(aiResult.unverified_hypotheses ?? []).length > 0 ? (
                      <div>
                        <div className="font-semibold">Unverified Hypotheses (Correlation Only)</div>
                        <ul className="mt-1 list-disc pl-5 text-amber-300">
                          {(aiResult.unverified_hypotheses as string[]).map((h) => (
                            <li key={h}>{h}</li>
                          ))}
                        </ul>
                      </div>
                    ) : null}

                    <div>
                      <div className="mb-1 font-semibold">Traceable Evidence References</div>
                      <div className="max-h-48 overflow-auto rounded border" style={{ borderColor: "var(--pt-border)" }}>
                        <table className="w-full text-left text-xs">
                          <thead>
                            <tr className="border-b" style={{ borderColor: "var(--pt-border)", color: "var(--pt-text-muted)" }}>
                              <th className="p-2">ID</th>
                              <th className="p-2">Source</th>
                              <th className="p-2">Target</th>
                              <th className="p-2">Measurement</th>
                            </tr>
                          </thead>
                          <tbody>
                            {((aiResult.evidence_references as Array<Record<string, any>>) ?? []).map((ev) => (
                              <tr key={ev.evidence_id} className="border-b last:border-b-0" style={{ borderColor: "var(--pt-border)" }}>
                                <td className="p-2 font-mono font-semibold">{ev.evidence_id}</td>
                                <td className="p-2 font-mono">{ev.source_type}</td>
                                <td className="p-2 font-mono">{ev.service_or_process}</td>
                                <td className="p-2 font-mono">{ev.measurement}</td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    </div>
                  </>
                )}
              </div>
            ) : null}
          </Panel>

          <Panel
            title="PulseQL Deterministic Compiler Console"
            subtitle="Read-only DSL validated through closed entity/column allowlists & bound SQL"
            actions={<Terminal size={18} className="text-sky-400" />}
          >
            <div className="mb-2 flex flex-wrap gap-1.5">
              {SAMPLE_QUERIES.map((sq, idx) => (
                <button
                  key={sq}
                  type="button"
                  onClick={() => setQueryText(sq)}
                  className="rounded border px-2 py-0.5 font-mono text-xs hover:bg-sky-500/10"
                  style={{ borderColor: "var(--pt-border)" }}
                >
                  Preset #{idx + 1}
                </button>
              ))}
            </div>
            <textarea
              rows={3}
              value={queryText}
              onChange={(e) => setQueryText(e.target.value)}
              className="w-full rounded border p-3 font-mono text-sm"
              style={{ backgroundColor: "var(--pt-bg)", borderColor: "var(--pt-border)" }}
            />
            <div className="mt-2 flex justify-end">
              <button
                type="button"
                onClick={() => execMut.mutate()}
                disabled={execMut.isPending}
                className="inline-flex items-center gap-1.5 rounded bg-emerald-600 px-4 py-1.5 text-sm font-semibold text-white hover:bg-emerald-700"
              >
                <Play size={14} /> Compile &amp; Execute PulseQL
              </button>
            </div>

            {queryResult ? (
              <div className="mt-4 space-y-2 text-sm">
                <div className="font-mono text-xs" style={{ color: "var(--pt-text-muted)" }}>
                  {queryResult.query_key} · rows={queryResult.row_count} · depth={queryResult.complexity?.depth} ·{" "}
                  {queryResult.execution_ms} ms
                </div>
                <pre className="overflow-x-auto rounded border p-2 font-mono text-xs" style={{ backgroundColor: "var(--pt-bg)", borderColor: "var(--pt-border)" }}>
                  {queryResult.generated_sql}
                </pre>
                {queryResult.rows.length > 0 ? (
                  <div className="max-h-64 overflow-auto rounded border" style={{ borderColor: "var(--pt-border)" }}>
                    <table className="w-full text-left text-xs">
                      <thead>
                        <tr className="border-b" style={{ borderColor: "var(--pt-border)", color: "var(--pt-text-muted)" }}>
                          {Object.keys(queryResult.rows[0]).map((col) => (
                            <th key={col} className="p-2 font-mono">
                              {col}
                            </th>
                          ))}
                        </tr>
                      </thead>
                      <tbody>
                        {queryResult.rows.map((r: Record<string, unknown>, idx: number) => (
                          <tr key={idx} className="border-b last:border-b-0" style={{ borderColor: "var(--pt-border)" }}>
                            {Object.keys(queryResult.rows[0]).map((col) => (
                              <td key={col} className="p-2 font-mono">
                                {String(r[col] ?? "—")}
                              </td>
                            ))}
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                ) : (
                  <div className="py-3 text-xs" style={{ color: "var(--pt-text-muted)" }}>
                    0 rows matched inside query bounds.
                  </div>
                )}
              </div>
            ) : null}
          </Panel>
        </div>

        <div className="space-y-5 xl:col-span-5">
          <Panel
            title="Human-Approved Action Proposals"
            subtitle="AI proposals require explicit SRE / Incident Commander approval before mutating local sandbox state"
            actions={<ShieldAlert size={18} className="text-amber-400" />}
          >
            {(proposalsQuery.data ?? []).length === 0 ? (
              <div className="py-4 text-sm" style={{ color: "var(--pt-text-muted)" }}>
                No pending AI remediation proposals.
              </div>
            ) : (
              <div className="space-y-2.5 text-sm">
                {(proposalsQuery.data ?? []).map((p: Record<string, any>) => (
                  <div
                    key={p.proposal_key}
                    className="rounded border p-3"
                    style={{ backgroundColor: "var(--pt-bg)", borderColor: "var(--pt-border)" }}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-mono font-bold">{p.proposal_key}</span>
                      <StatusBadge status={p.status} />
                    </div>
                    <div className="mt-1 font-mono text-xs">
                      {p.action_code} → {p.target_service ?? "global"}
                    </div>
                    <div className="mt-1 text-xs" style={{ color: "var(--pt-text-muted)" }}>
                      {p.rationale}
                    </div>
                    {p.status === "PENDING_APPROVAL" ? (
                      <div className="mt-2.5 flex gap-2">
                        <button
                          type="button"
                          onClick={() => decideMut.mutate({ key: p.proposal_key, decision: "APPROVE" })}
                          className="rounded bg-emerald-600 px-2.5 py-1 text-xs font-semibold text-white hover:bg-emerald-700"
                        >
                          Approve &amp; Execute
                        </button>
                        <button
                          type="button"
                          onClick={() => decideMut.mutate({ key: p.proposal_key, decision: "REJECT" })}
                          className="rounded border px-2.5 py-1 text-xs"
                          style={{ borderColor: "var(--pt-border)" }}
                        >
                          Reject
                        </button>
                      </div>
                    ) : null}
                  </div>
                ))}
              </div>
            )}
          </Panel>

          <Panel title="Allowed PulseQL Entities & Columns" subtitle="Closed schema boundary (zero credentials or ground truth)">
            <div className="max-h-60 space-y-2 overflow-y-auto text-xs">
              {Object.entries(schemaQuery.data?.entities ?? {}).map(([ent, meta]) => (
                <div key={ent} className="border-b pb-1.5 last:border-b-0" style={{ borderColor: "var(--pt-border)" }}>
                  <div className="font-mono font-bold">{ent}</div>
                  <div className="font-mono" style={{ color: "var(--pt-text-muted)" }}>
                    {meta.columns.join(", ")}
                  </div>
                </div>
              ))}
            </div>
          </Panel>

          <Panel title="PulseQL Audit Trail" subtitle="Every EXECUTED and BLOCKED compilation attempt">
            <div className="max-h-56 space-y-2 overflow-y-auto text-xs">
              {(historyQuery.data ?? []).map((h: Record<string, any>) => (
                <div key={h.query_key} className="border-b pb-1.5 last:border-b-0" style={{ borderColor: "var(--pt-border)" }}>
                  <div className="flex items-center justify-between">
                    <span className="font-mono font-semibold">{h.query_key}</span>
                    <StatusBadge status={h.status === "BLOCKED" ? "ERROR" : "OK"} />
                  </div>
                  <div className="truncate font-mono" style={{ color: "var(--pt-text-muted)" }}>
                    {h.actor_email} · {h.row_count} rows · {formatTime(h.created_at)}
                  </div>
                </div>
              ))}
            </div>
          </Panel>
        </div>
      </div>
    </div>
  );
}
