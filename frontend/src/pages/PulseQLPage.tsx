import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Cpu, Play, ShieldAlert, Terminal } from "lucide-react";
import { useEffect, useMemo, useState, type FormEvent } from "react";
import { useSearchParams } from "react-router-dom";
import { ConfirmDialog } from "../components/ConfirmDialog";
import { DataTable, type DataTableColumn } from "../components/DataTable";
import { useToast } from "../components/Toast";
import { EmptyState, ErrorBanner, PageHeader, Panel, StatusBadge, formatTime } from "../components/ui";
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
  const { notify } = useToast();
  const [searchParams] = useSearchParams();
  const initialQuery = searchParams.get("q") || SAMPLE_QUERIES[0];

  const [queryText, setQueryText] = useState(initialQuery);
  const [question, setQuestion] = useState(
    "Investigate payment-service latency anomalies over the last 30 minutes"
  );
  const [error, setError] = useState<string | null>(null);
  const [queryResult, setQueryResult] = useState<Record<string, any> | null>(null);
  const [aiResult, setAiResult] = useState<Record<string, any> | null>(null);
  const [rejectKey, setRejectKey] = useState<string | null>(null);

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
      notify(`Compiled ${res.query_key}: ${res.row_count} row(s) in ${res.execution_ms} ms.`);
      qc.invalidateQueries({ queryKey: ["pulseql-history"] });
    },
    onError: (e: Error) => setError(e.message),
  });

  const aiMut = useMutation({
    mutationFn: () => api.aiInvestigate(question),
    onSuccess: (res) => {
      setError(null);
      setAiResult(res);
      notify(
        res.abstained
          ? "Investigation abstained due to insufficient evidence."
          : `Investigation retrieved ${Array.isArray(res.evidence_references) ? res.evidence_references.length : 0} evidence reference(s).`,
        "info"
      );
      qc.invalidateQueries({ queryKey: ["pulseql-history"] });
      qc.invalidateQueries({ queryKey: ["ai-proposals"] });
    },
    onError: (e: Error) => setError(e.message),
  });

  const decideMut = useMutation({
    mutationFn: ({ key, decision }: { key: string; decision: "APPROVE" | "REJECT" }) =>
      api.aiDecideProposal(key, decision),
    onSuccess: (_res, vars) => {
      setError(null);
      setRejectKey(null);
      notify(
        vars.decision === "APPROVE"
          ? `Proposal ${vars.key} approved and executed in local sandbox.`
          : `Proposal ${vars.key} rejected.`,
        vars.decision === "APPROVE" ? "ok" : "info"
      );
      qc.invalidateQueries({ queryKey: ["ai-proposals"] });
      qc.invalidateQueries({ queryKey: ["faults"] });
    },
    onError: (e: Error) => {
      setRejectKey(null);
      setError(e.message);
    },
  });

  const handleAiSubmit = (e: FormEvent) => {
    e.preventDefault();
    if (!question.trim()) return;
    aiMut.mutate();
  };

  const pStatus = schemaQuery.data?.provider_status;

  const resultCols = useMemo<DataTableColumn<Record<string, unknown>>[]>(() => {
    const rows = (queryResult?.rows as Array<Record<string, unknown>>) ?? [];
    if (rows.length === 0) return [];
    return Object.keys(rows[0]).map((col) => ({
      key: col,
      header: col,
      minWidth: 130,
      sortValue: (r) => {
        const val = r[col];
        return typeof val === "number" || typeof val === "string" ? val : String(val ?? "");
      },
      render: (r) => (
        <span className="font-mono text-[12.5px] tabular-nums">{String(r[col] ?? "—")}</span>
      ),
    }));
  }, [queryResult]);

  const evidenceCols: DataTableColumn<Record<string, any>>[] = [
    {
      key: "evidence_id",
      header: "ID",
      minWidth: 85,
      render: (ev) => <span className="font-mono font-bold">{ev.evidence_id}</span>,
    },
    {
      key: "source_type",
      header: "Source",
      minWidth: 100,
      render: (ev) => <span className="font-mono text-[12.5px]">{ev.source_type}</span>,
    },
    {
      key: "target",
      header: "Target",
      minWidth: 150,
      render: (ev) => <span className="font-mono text-[12.5px]">{ev.service_or_process}</span>,
    },
    {
      key: "measurement",
      header: "Measurement",
      minWidth: 200,
      render: (ev) => <span className="font-mono text-[12.5px] tabular-nums">{ev.measurement}</span>,
    },
  ];

  const auditCols: DataTableColumn<Record<string, any>>[] = [
    {
      key: "query_key",
      header: "Query Key",
      minWidth: 160,
      render: (h) => <span className="font-mono text-[12.5px] font-bold">{h.query_key}</span>,
    },
    {
      key: "status",
      header: "Status",
      minWidth: 105,
      render: (h) => <StatusBadge status={h.status === "BLOCKED" ? "ERROR" : "OK"} />,
    },
    {
      key: "actor",
      header: "Actor",
      minWidth: 175,
      render: (h) => <span className="font-mono text-[12px]">{h.actor_email}</span>,
    },
    {
      key: "rows",
      header: "Rows",
      align: "right",
      minWidth: 80,
      render: (h) => <span className="font-mono tabular-nums">{h.row_count}</span>,
    },
    {
      key: "time",
      header: "Executed",
      minWidth: 160,
      render: (h) => (
        <span className="font-mono text-[12px]" style={{ color: "var(--pt-text-muted)" }}>
          {formatTime(h.created_at)}
        </span>
      ),
    },
  ];

  return (
    <div className="space-y-5">
      <PageHeader
        title="PulseQL Investigation Studio & AI Assistant"
        subtitle="Closed-allowlist typed query language, parameterized SQL compilation, evidence-first AI assistant, and human-approved remediation."
        actions={
          pStatus ? (
            <div
              className="pt-subcard flex flex-wrap items-center gap-2 px-3 py-1.5 font-mono text-[12px]"
            >
              <StatusBadge status={pStatus.external_llm_configured ? "LIVE" : "PARTIAL"} />
              <span>
                {pStatus.external_llm_configured ? "External LLM Active" : "Deterministic AST Mode (LLM Inactive)"} ·{" "}
                {pStatus.ai_provider} · Max Depth {pStatus.max_expression_depth} · Row Cap {pStatus.max_rows}
              </span>
            </div>
          ) : null
        }
      />

      {error ? <ErrorBanner message={error} /> : null}

      <div className="grid gap-5 xl:grid-cols-12">
        <div className="space-y-5 xl:col-span-8">
          <Panel
            title="PulseQL Deterministic Compiler Console"
            subtitle="Read-only DSL validated through closed entity/column allowlists & parameterized SQLAlchemy compilation"
            actions={<Terminal size={17} style={{ color: "var(--pt-accent)" }} aria-hidden="true" />}
          >
            <div className="mb-2.5 flex flex-wrap items-center gap-1.5">
              <span className="pt-label mr-1">Presets:</span>
              {SAMPLE_QUERIES.map((sq, idx) => (
                <button
                  key={sq}
                  type="button"
                  onClick={() => setQueryText(sq)}
                  className="pt-btn pt-btn-secondary pt-btn-sm font-mono"
                >
                  Preset #{idx + 1}
                </button>
              ))}
            </div>
            <label className="sr-only" htmlFor="pulseql-editor">
              PulseQL query editor
            </label>
            <textarea
              id="pulseql-editor"
              rows={4}
              value={queryText}
              onChange={(e) => setQueryText(e.target.value)}
              spellCheck={false}
              className="pt-textarea font-mono text-[13.5px] leading-relaxed"
            />
            <div className="mt-2.5 flex flex-wrap items-center justify-between gap-2">
              <span className="font-mono text-[12px]" style={{ color: "var(--pt-text-muted)" }}>
                Read-only · Ground truth &amp; auth tables strictly blocked
              </span>
              <button
                type="button"
                onClick={() => execMut.mutate()}
                disabled={execMut.isPending}
                className="pt-btn pt-btn-success"
              >
                <Play size={14} /> {execMut.isPending ? "Compiling..." : "Compile & Execute PulseQL"}
              </button>
            </div>

            {queryResult ? (
              <div className="mt-4 space-y-3 border-t pt-4" style={{ borderColor: "var(--pt-border)" }}>
                <div className="flex flex-wrap items-center gap-3 font-mono text-[12px]" style={{ color: "var(--pt-text-secondary)" }}>
                  <StatusBadge status="OK" />
                  <span className="font-bold">{queryResult.query_key}</span>
                  <span>rows={queryResult.row_count}</span>
                  <span>depth={queryResult.complexity?.depth}</span>
                  <span>time={queryResult.execution_ms} ms</span>
                </div>
                <pre
                  className="pt-subcard pt-scroll-x p-3 font-mono text-[12px]"
                  style={{ color: "var(--pt-text-secondary)" }}
                >
                  {queryResult.generated_sql}
                </pre>
                {resultCols.length > 0 ? (
                  <DataTable
                    data={(queryResult.rows as Array<Record<string, unknown>>) ?? []}
                    columns={resultCols}
                    rowKey={(_, idx) => String(idx)}
                    pageSize={10}
                    ariaLabel="PulseQL query results"
                  />
                ) : (
                  <EmptyState
                    title="0 rows returned"
                    description="Query compiled cleanly inside allowlist bounds with no matching records."
                  />
                )}
              </div>
            ) : null}
          </Panel>

          <Panel
            title="Evidence-First AI Investigation Assistant"
            subtitle="Translates operational questions into typed PulseQL queries; never executes raw SQL or mutating actions autonomously"
            actions={<Cpu size={17} style={{ color: "var(--pt-accent)" }} aria-hidden="true" />}
          >
            <form onSubmit={handleAiSubmit} className="flex flex-wrap gap-2">
              <label className="sr-only" htmlFor="ai-question-input">
                Operational investigation question
              </label>
              <input
                id="ai-question-input"
                type="text"
                value={question}
                onChange={(e) => setQuestion(e.target.value)}
                placeholder="Ask an operational question (e.g. Why is payment-service degraded?)..."
                className="pt-input min-w-[240px] flex-1"
              />
              <button type="submit" disabled={aiMut.isPending} className="pt-btn pt-btn-primary">
                {aiMut.isPending ? "Investigating..." : "Investigate"}
              </button>
            </form>

            {aiResult ? (
              <div className="mt-4 space-y-3 border-t pt-4 text-[13.5px]" style={{ borderColor: "var(--pt-border)" }}>
                <div className="flex flex-wrap items-center gap-2 font-mono text-[12px]">
                  <StatusBadge status={aiResult.abstained ? "PARTIAL" : "OK"} />
                  <span>ai_mode={String(aiResult.ai_mode)}</span>
                  <span>rows_inspected={String(aiResult.total_rows_inspected)}</span>
                  <span>cost=${String(aiResult.estimated_cost_usd)}</span>
                </div>
                <div className="pt-subcard px-3 py-2 text-[12.5px]" style={{ color: "var(--pt-text-secondary)" }}>
                  {String(aiResult.translator_note)}
                </div>

                {aiResult.abstained ? (
                  <div
                    className="rounded border p-3 text-[13px]"
                    style={{
                      backgroundColor: "var(--pt-warn-bg)",
                      borderColor: "var(--pt-warn-border)",
                      color: "var(--pt-warn)",
                    }}
                  >
                    <strong>Abstention Notice:</strong> {String(aiResult.abstention_reason)}
                  </div>
                ) : (
                  <>
                    <div className="grid gap-3 md:grid-cols-2">
                      {(aiResult.observed_facts ?? []).length > 0 ? (
                        <div className="pt-subcard p-3">
                          <div className="text-[13px] font-bold">Observed Facts</div>
                          <ul
                            className="mt-1.5 list-disc space-y-1 pl-4 text-[12.5px]"
                            style={{ color: "var(--pt-text-secondary)" }}
                          >
                            {(aiResult.observed_facts as string[]).map((f) => (
                              <li key={f}>{f}</li>
                            ))}
                          </ul>
                        </div>
                      ) : null}

                      {(aiResult.unverified_hypotheses ?? []).length > 0 ? (
                        <div
                          className="rounded border p-3"
                          style={{
                            backgroundColor: "var(--pt-warn-bg)",
                            borderColor: "var(--pt-warn-border)",
                            color: "var(--pt-warn)",
                          }}
                        >
                          <div className="text-[13px] font-bold">
                            Unverified Hypotheses (Correlation Only)
                          </div>
                          <ul className="mt-1.5 list-disc space-y-1 pl-4 text-[12.5px]">
                            {(aiResult.unverified_hypotheses as string[]).map((h) => (
                              <li key={h}>{h}</li>
                            ))}
                          </ul>
                        </div>
                      ) : null}
                    </div>

                    <div>
                      <div className="mb-2 text-[13px] font-bold">Traceable Evidence References</div>
                      <DataTable
                        data={((aiResult.evidence_references as Array<Record<string, any>>) ?? [])}
                        columns={evidenceCols}
                        rowKey={(ev) => String(ev.evidence_id)}
                        paginate={false}
                        ariaLabel="AI investigation evidence references"
                      />
                    </div>
                  </>
                )}
              </div>
            ) : null}
          </Panel>
        </div>

        <div className="space-y-5 xl:col-span-4">
          <Panel
            title="Human-Approved Action Proposals"
            subtitle="Requires explicit SRE / Incident Commander approval before mutating local sandbox state"
            actions={<ShieldAlert size={17} style={{ color: "var(--pt-warn)" }} aria-hidden="true" />}
          >
            {(proposalsQuery.data ?? []).length === 0 ? (
              <EmptyState title="No pending AI proposals" />
            ) : (
              <div className="space-y-2.5 text-[13px]">
                {(proposalsQuery.data ?? []).map((p: Record<string, any>) => (
                  <div key={p.proposal_key} className="pt-subcard p-3">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="font-mono font-bold">{p.proposal_key}</span>
                      <StatusBadge status={p.status} />
                    </div>
                    <div className="mt-1 font-mono text-[12px] font-semibold">
                      {p.action_code} → {p.target_service ?? "global"}
                    </div>
                    <div className="mt-1 text-[12.5px]" style={{ color: "var(--pt-text-muted)" }}>
                      {p.rationale}
                    </div>
                    {p.status === "PENDING_APPROVAL" ? (
                      <div className="mt-2.5 flex flex-wrap gap-2">
                        <button
                          type="button"
                          onClick={() => decideMut.mutate({ key: p.proposal_key, decision: "APPROVE" })}
                          disabled={decideMut.isPending}
                          className="pt-btn pt-btn-success pt-btn-sm"
                        >
                          Approve &amp; Execute
                        </button>
                        <button
                          type="button"
                          onClick={() => setRejectKey(p.proposal_key)}
                          disabled={decideMut.isPending}
                          className="pt-btn pt-btn-secondary pt-btn-sm"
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

          <Panel
            title="Allowed Entities & Columns"
            subtitle="Closed read-only schema allowlist (no credentials or ground truth)"
          >
            <div className="divide-y text-[12px]" style={{ borderColor: "var(--pt-border)" }}>
              {Object.entries(schemaQuery.data?.entities ?? {}).map(([ent, meta]) => (
                <div key={ent} className="py-2">
                  <div className="font-mono font-bold">{ent}</div>
                  <div className="mt-0.5 font-mono leading-relaxed" style={{ color: "var(--pt-text-muted)" }}>
                    {meta.columns.join(", ")}
                  </div>
                </div>
              ))}
            </div>
          </Panel>
        </div>
      </div>

      {/* Full-width PulseQL Audit Trail DataTable */}
      <Panel
        title="PulseQL Audit Trail"
        subtitle="Every EXECUTED and BLOCKED compilation attempt"
      >
        <DataTable
          data={historyQuery.data ?? []}
          columns={auditCols}
          rowKey={(h) => String(h.query_key)}
          searchPlaceholder="Filter audit trail by key or actor..."
          searchText={(h) => `${h.query_key} ${h.actor_email} ${h.status}`}
          pageSize={10}
          emptyTitle="No PulseQL queries recorded yet"
          ariaLabel="PulseQL Audit Trail"
        />
      </Panel>

      <ConfirmDialog
        open={Boolean(rejectKey)}
        title={`Reject AI Proposal ${rejectKey ?? ""}?`}
        description="This marks the proposed mitigation as rejected and writes an audited decision event."
        confirmLabel="Confirm Reject"
        variant="warn"
        busy={decideMut.isPending}
        onConfirm={() => rejectKey && decideMut.mutate({ key: rejectKey, decision: "REJECT" })}
        onCancel={() => setRejectKey(null)}
      />
    </div>
  );
}
