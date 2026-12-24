export interface HealthResponse {
  status: string;
  service: string;
  environment: string;
  telemetry_mode: string;
  database_ready: boolean;
  timestamp: string;
}

export interface BusinessUnit {
  id: number;
  code: string;
  name: string;
  region: string;
  description: string;
}

export interface Team {
  id: number;
  code: string;
  name: string;
  on_call_email_synthetic: string;
}

export interface UserSummary {
  id: number;
  email_synthetic: string;
  display_name: string;
  role: string;
  is_active: boolean;
}

export interface OrganizationSummary {
  id: number;
  slug: string;
  name: string;
  industry: string;
  description: string;
  business_units: BusinessUnit[];
  teams: Team[];
  users: UserSummary[];
  counts: Record<string, number>;
  phase_status: {
    current_milestone: string;
    implemented_modules: string[];
    planned_modules?: Record<string, string>;
    external_dependencies_status?: Record<string, string>;
  };
}

export interface ConfigItem {
  id: number;
  ci_key: string;
  name: string;
  ci_type: string;
  layer: string;
  criticality: string;
  environment: string;
  status: string;
  endpoint_url: string | null;
  metadata_json: Record<string, unknown>;
  updated_at: string;
}

export interface CIRelationship {
  id: number;
  source_ci_key: string;
  target_ci_key: string;
  relationship_type: string;
  criticality: string;
}

export interface CMDBGraph {
  organization_slug: string;
  nodes: ConfigItem[];
  edges: CIRelationship[];
}

export interface ConfigItemDependencies {
  item: ConfigItem;
  upstream: ConfigItem[];
  downstream: ConfigItem[];
}

export interface ProcessStage {
  stage_order: number;
  stage_code: string;
  name: string;
  responsible_ci_key: string | null;
  description: string;
}

export interface BusinessProcess {
  code: string;
  name: string;
  template_type: string;
  description: string;
  is_live: boolean;
  sla_target_seconds: number;
  stages: ProcessStage[];
  transaction_counts: Record<string, number>;
}

export interface ProcessTransaction {
  id: number;
  transaction_key: string;
  order_id: string | null;
  invoice_id: string | null;
  payment_id: string | null;
  shipment_id: string | null;
  purchase_order_id: string | null;
  production_order_id: string | null;
  period_key: string | null;
  integration_message_id: string | null;
  trace_id: string | null;
  customer_ref: string | null;
  currency: string;
  amount_cents: number;
  status: string;
  current_stage_code: string | null;
  failure_reason: string | null;
  started_at: string;
  completed_at: string | null;
  updated_at: string;
}

export interface IntegrationMessageItem {
  id: number;
  message_id: string;
  correlation_id: string | null;
  trace_id: string | null;
  source_service: string;
  target_service: string;
  event_type: string;
  business_key: string | null;
  status: string;
  attempt_count: number;
  last_error: string | null;
  payload_json: Record<string, unknown>;
  created_at: string;
  updated_at: string;
}

export interface JobRunItem {
  id: number;
  job_run_id: string;
  job_code: string;
  job_name: string;
  status: string;
  scheduled_for: string;
  started_at: string;
  completed_at: string | null;
  duration_ms: number | null;
  retry_count: number;
  summary_json: Record<string, unknown>;
  error_message: string | null;
}

export interface StageEvent {
  id: number;
  stage_code: string;
  ci_key: string | null;
  status: string;
  trace_id: string | null;
  span_id: string | null;
  duration_ms: number | null;
  message: string;
  payload_json: Record<string, unknown>;
  occurred_at: string;
}

export interface ProcessTransactionDetail extends ProcessTransaction {
  process_code: string;
  events: StageEvent[];
}

export interface SpanItem {
  trace_id: string;
  span_id: string;
  parent_span_id: string | null;
  service_name: string;
  operation_name: string;
  status_code: string;
  duration_ms: number;
  attributes: Record<string, unknown>;
  started_at: string;
}

export interface AuditEvent {
  id: number;
  sequence_no: number;
  actor_type: string;
  actor_id: string;
  action: string;
  resource_type: string;
  resource_id: string;
  request_id: string | null;
  details_json: Record<string, unknown>;
  prev_hash: string;
  event_hash: string;
  occurred_at: string;
}

export interface AuditChainVerifyResponse {
  verified: boolean;
  total_events_in_chain: number;
  organization_events: number;
  chained_events: number;
  legacy_unchained_events: number;
  latest_sequence_no: number;
  latest_hash: string | null;
  broken_event_id: number | null;
  broken_reason: string | null;
  storage_notice: string;
}

export interface OtlpMetricSampleItem {
  id: number;
  service_name: string;
  metric_name: string;
  metric_type: string;
  unit: string;
  value: number;
  sample_count: number | null;
  attributes: Record<string, unknown>;
  recorded_at: string;
}

export interface OtlpLogRecordItem {
  id: number;
  trace_id: string | null;
  span_id: string | null;
  service_name: string;
  severity_text: string;
  severity_number: number;
  body: string;
  attributes: Record<string, unknown>;
  observed_at: string;
}

const rawApiBase = import.meta.env.VITE_API_BASE_URL as string | undefined;
const API_BASE =
  rawApiBase !== undefined && rawApiBase.trim() !== ""
    ? rawApiBase.replace(/\/+$/, "")
    : import.meta.env.PROD
      ? ""
      : "http://127.0.0.1:8000";
const LEGACY_TOKEN_STORAGE_KEY = "pt-auth-token";
const CSRF_COOKIE_NAME = "pt_csrf";

export { API_BASE };

function readCookie(name: string): string | null {
  if (typeof document === "undefined" || !document.cookie) return null;
  const prefix = `${name}=`;
  for (const part of document.cookie.split(";")) {
    const trimmed = part.trim();
    if (trimmed.startsWith(prefix)) {
      return decodeURIComponent(trimmed.slice(prefix.length));
    }
  }
  return null;
}

export function getCsrfToken(): string | null {
  return readCookie(CSRF_COOKIE_NAME);
}

export function getStoredToken(): string | null {
  // Sessions are stored strictly in HttpOnly cookies; bearer tokens are never kept in localStorage.
  return null;
}

export function setStoredToken(_token: string): void {
  if (typeof window === "undefined") return;
  window.localStorage.removeItem(LEGACY_TOKEN_STORAGE_KEY);
}

export function clearStoredToken(): void {
  if (typeof window === "undefined") return;
  window.localStorage.removeItem(LEGACY_TOKEN_STORAGE_KEY);
}

function buildHeaders(
  method: string,
  extra?: Record<string, string>
): Record<string, string> {
  const headers: Record<string, string> = { ...(extra ?? {}) };
  if (method !== "GET" && method !== "HEAD" && method !== "OPTIONS") {
    const csrf = getCsrfToken();
    if (csrf) {
      headers["X-CSRF-Token"] = csrf;
    }
  }
  return headers;
}

async function handleResp<T>(resp: Response, dispatchExpiry = true): Promise<T> {
  if (resp.status === 401 && dispatchExpiry && typeof window !== "undefined") {
    clearStoredToken();
    window.dispatchEvent(new CustomEvent("pt-auth-expired"));
  }
  if (!resp.ok) {
    let message = `Request failed (${resp.status})`;
    try {
      const body = (await resp.json()) as { error?: { message?: string }; detail?: string };
      if (body.error?.message) message = body.error.message;
      else if (body.detail) message = body.detail;
    } catch {
      // keep default message
    }
    throw new Error(message);
  }
  return (await resp.json()) as T;
}

async function apiGet<T>(path: string, dispatchExpiry = true): Promise<T> {
  const resp = await fetch(`${API_BASE}${path}`, {
    credentials: "include",
    headers: buildHeaders("GET"),
  });
  return handleResp<T>(resp, dispatchExpiry);
}

async function apiPost<T>(path: string, body?: unknown): Promise<T> {
  const resp = await fetch(`${API_BASE}${path}`, {
    method: "POST",
    credentials: "include",
    headers: buildHeaders("POST", { "Content-Type": "application/json" }),
    body: body !== undefined ? JSON.stringify(body) : undefined,
  });
  return handleResp<T>(resp);
}

async function apiPatch<T>(path: string, body: unknown): Promise<T> {
  const resp = await fetch(`${API_BASE}${path}`, {
    method: "PATCH",
    credentials: "include",
    headers: buildHeaders("PATCH", { "Content-Type": "application/json" }),
    body: JSON.stringify(body),
  });
  return handleResp<T>(resp);
}

export interface SimulationRunItem {
  run_key: string;
  name: string;
  process_code: string;
  status: string;
  orders_per_minute: number;
  concurrency: number;
  duration_seconds: number;
  random_seed: number;
  min_amount: number;
  max_amount: number;
  failure_probability: number;
  participating_services: string[];
  stats: {
    generated?: number;
    succeeded?: number;
    failed?: number;
    avg_latency_ms?: number;
    last_error?: string | null;
  };
  started_at: string;
  paused_at: string | null;
  ended_at: string | null;
}

export interface FaultInjectionItem {
  fault_id: string;
  experiment_id: string | null;
  target_service: string;
  fault_type: string;
  intensity: number;
  params: Record<string, unknown>;
  active: boolean;
  auto_rolled_back: boolean;
  started_at: string;
  expires_at: string;
  deactivated_at: string | null;
  created_by: string;
}

export interface FaultCatalogResponse {
  sandbox_enabled: boolean;
  environment_tag: string;
  supported_services: string[];
  fault_types: Array<{
    fault_type: string;
    label: string;
    unit: string;
    default_intensity: number;
    max_intensity: number;
  }>;
}

export interface ServiceMetricSummary {
  service_name: string;
  span_count: number;
  error_count: number;
  error_rate: number;
  success_rate: number;
  throughput_rpm: number;
  mean_ms: number;
  p50_ms: number;
  p95_ms: number;
  p99_ms: number | null;
  status: string;
}

export interface TelemetryTimeseriesBucket {
  timestamp: string;
  request_count: number;
  error_count: number;
  error_rate: number;
  mean_ms: number;
  p50_ms: number;
  p95_ms: number;
}

export interface TelemetryMetricsResponse {
  window_minutes: number;
  generated_at: string;
  total_spans: number;
  error_count: number;
  error_rate: number;
  success_rate: number;
  throughput_rpm: number;
  mean_ms: number;
  p50_ms: number;
  p95_ms: number;
  p99_ms: number | null;
  services: ServiceMetricSummary[];
  timeseries: TelemetryTimeseriesBucket[];
}

export interface TopologyMetricsResponse {
  window_minutes: number;
  services: Record<string, ServiceMetricSummary>;
  observed_edges: Array<{
    source: string;
    target: string;
    call_count: number;
    error_count: number;
  }>;
  open_incidents_by_service: Record<
    string,
    Array<{ incident_key: string; severity: string; status: string; title: string }>
  >;
}

export interface AlertItem {
  alert_key: string;
  fingerprint: string;
  source_service: string;
  title: string;
  severity: string;
  status: string;
  metric_name: string;
  observed_value: number;
  threshold_value: number;
  occurrence_count: number;
  incident_key: string | null;
  first_seen_at: string;
  last_seen_at: string;
}

export interface IncidentItem {
  incident_key: string;
  title: string;
  description: string;
  severity: string;
  priority: string;
  status: string;
  affected_service: string;
  affected_services: string[];
  affected_processes: string[];
  assigned_team: string | null;
  assigned_to: string | null;
  problem_key?: string | null;
  related_change_key?: string | null;
  recommended_runbook_key?: string | null;
  rca_summary: {
    score_methodology?: string;
    observed_facts?: string[];
    derived_findings?: string[];
    observed_business_impact?: Array<{
      process_code: string;
      affected_technical_service: string;
      affected_transactions: string[];
      observed_degradation: string;
      attribution_rationale: string;
    }>;
    potential_blast_radius?: {
      upstream_services: string[];
      downstream_services: string[];
      affected_processes: string[];
    };
    suspected_causes?: Array<{
      rank: number;
      service: string;
      cause_category: string;
      confidence_score: number;
      evidence_score?: number;
      summary: string;
      evidence: string[];
      evidence_breakdown?: Record<string, number>;
    }>;
    unverified_hypotheses?: string[];
    sample_trace_ids?: string[];
    affected_transactions?: string[];
  } | null;
  resolution_summary: string | null;
  acknowledged_at: string | null;
  resolved_at: string | null;
  closed_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface IncidentDetailResponse {
  incident: IncidentItem;
  timeline: Array<{
    id: number;
    event_type: string;
    actor: string;
    from_status: string | null;
    to_status: string | null;
    summary: string;
    occurred_at: string;
  }>;
  comments: Array<{
    id: number;
    author: string;
    body: string;
    created_at: string;
  }>;
  evidence: Array<{
    id: number;
    evidence_type: string;
    source_service: string;
    reference_id: string | null;
    summary: string;
    data: Record<string, unknown>;
    created_at: string;
  }>;
  alerts: Array<{
    alert_key: string;
    title: string;
    severity: string;
    status: string;
    metric_name: string;
    observed_value: number;
    threshold_value: number;
    occurrence_count: number;
  }>;
}

export interface AuthUserProfile {
  id: number;
  email_synthetic: string;
  display_name: string;
  role: string;
  is_active: boolean;
  has_password: boolean;
  permissions: string[];
  team_id: number | null;
}

export interface ScenarioDefinitionItem {
  scenario_id: string;
  name: string;
  description: string;
  category: string;
  severity: string;
  compound: boolean;
  execution_status: "EXECUTABLE" | "DOCUMENTED_ONLY";
  affected_services: string[];
  applicable_processes: string[];
  supported_fault_mechanisms: Array<{
    target_service: string;
    fault_type: string;
    default_intensity: number;
    ttl_seconds: number;
  }>;
  expected_telemetry_signatures: string[];
  expected_business_consequences: string[];
  ground_truth_root_cause: string;
}

export interface ProblemRecordItem {
  problem_key: string;
  title: string;
  description: string;
  status: string;
  root_cause_summary: string;
  known_error_ref: string | null;
  workaround: string;
  corrective_action: string;
  owner_team: string | null;
  assignee: string | null;
  affected_services: string[];
  affected_processes: string[];
  linked_incident_keys: string[];
  recurrence_count: number;
  created_at: string;
  updated_at: string;
}

export interface ChangeRequestItem {
  change_key: string;
  title: string;
  description: string;
  category: string;
  risk_level: string;
  status: string;
  target_service: string;
  owner_email: string;
  approver_email: string | null;
  implementation_plan: string;
  validation_plan: string;
  rollback_plan: string;
  deployed_at: string | null;
  linked_incident_keys: string[];
  created_at: string;
}

export interface RunbookDocItem {
  runbook_key: string;
  title: string;
  category: string;
  version: string;
  risk_level: string;
  requires_approval: boolean;
  owner_team: string | null;
  target_service: string | null;
  prerequisites: string[];
  steps: Array<Record<string, unknown>>;
  expected_outcome: string;
  updated_at: string;
}

export interface RunbookExecItem {
  execution_key: string;
  runbook_key: string;
  incident_key: string | null;
  status: string;
  requested_by: string;
  approved_by: string | null;
  step_results: Array<Record<string, unknown>>;
  executed_at: string;
  completed_at: string | null;
}

export interface SLOEvaluationItem {
  slo_key: string;
  name: string;
  objective_type: "SLO" | "SLA";
  target_service: string | null;
  process_code: string | null;
  metric_name: string;
  target_value: number;
  window_days: number;
  actual_value: number | null;
  sample_size: number;
  met: boolean | null;
  breached: boolean;
  error_budget_total_pct: number | null;
  error_budget_consumed_pct: number | null;
  error_budget_remaining_pct: number | null;
  calculation_methodology: string;
}

export interface ExperimentItem {
  experiment_id: string;
  scenario_code: string;
  injected_service: string;
  injected_fault_type: string;
  injected_params: Record<string, unknown>;
  baseline_metrics: Record<string, unknown>;
  incident_key: string | null;
  status: string;
  started_at: string;
  completed_at: string | null;
  evaluation_report: Record<string, unknown> | null;
}

export const api = {
  health: () => apiGet<HealthResponse>("/api/v1/health"),
  organization: () => apiGet<OrganizationSummary>("/api/v1/organizations/current"),
  cmdbGraph: () => apiGet<CMDBGraph>("/api/v1/cmdb/graph"),
  ciDependencies: (ciKey: string) =>
    apiGet<ConfigItemDependencies>(`/api/v1/cmdb/items/${encodeURIComponent(ciKey)}/dependencies`),
  processes: () => apiGet<BusinessProcess[]>("/api/v1/processes"),
  processTransactions: (code: string) =>
    apiGet<ProcessTransaction[]>(`/api/v1/processes/${encodeURIComponent(code)}/transactions?limit=50`),
  searchTransactions: (q: string) =>
    apiGet<ProcessTransaction[]>(`/api/v1/transactions/search?q=${encodeURIComponent(q)}`),
  transactionDetail: (txKey: string) =>
    apiGet<ProcessTransactionDetail>(`/api/v1/transactions/${encodeURIComponent(txKey)}`),
  traceSpans: (traceId: string) =>
    apiGet<SpanItem[]>(`/api/v1/telemetry/traces/${encodeURIComponent(traceId)}`),
  recentSpans: (serviceName?: string, limit = 100) =>
    apiGet<SpanItem[]>(
      `/api/v1/telemetry/spans?limit=${limit}${serviceName ? `&service_name=${encodeURIComponent(serviceName)}` : ""}`
    ),
  telemetryMetrics: (windowMinutes = 15, serviceName?: string) =>
    apiGet<TelemetryMetricsResponse>(
      `/api/v1/telemetry/metrics?window_minutes=${windowMinutes}${serviceName ? `&service_name=${encodeURIComponent(serviceName)}` : ""}`
    ),
  topologyMetrics: (windowMinutes = 15) =>
    apiGet<TopologyMetricsResponse>(`/api/v1/telemetry/topology-metrics?window_minutes=${windowMinutes}`),
  telemetryOtlpMetrics: (windowMinutes = 60, serviceName?: string) =>
    apiGet<OtlpMetricSampleItem[]>(
      `/api/v1/telemetry/otlp-metrics?window_minutes=${windowMinutes}${serviceName ? `&service_name=${encodeURIComponent(serviceName)}` : ""}`
    ),
  telemetryLogs: (windowMinutes = 60, serviceName?: string, traceId?: string) => {
    const sp = new URLSearchParams({ window_minutes: String(windowMinutes) });
    if (serviceName) sp.set("service_name", serviceName);
    if (traceId) sp.set("trace_id", traceId);
    return apiGet<OtlpLogRecordItem[]>(`/api/v1/telemetry/logs?${sp.toString()}`);
  },
  integrationMessages: () => apiGet<IntegrationMessageItem[]>("/api/v1/integrations/messages?limit=100"),
  jobRuns: () => apiGet<JobRunItem[]>("/api/v1/jobs/runs?limit=100"),
  auditEvents: () => apiGet<AuditEvent[]>("/api/v1/audit/events?limit=100"),
  auditVerify: () => apiGet<AuditChainVerifyResponse>("/api/v1/audit/verify"),
  downloadAuditNdjson: async (): Promise<{
    verified: boolean;
    exportedCount: string;
    payloadSha256: string;
  }> => {
    const resp = await fetch(`${API_BASE}/api/v1/audit/export`, {
      credentials: "include",
      headers: buildHeaders("GET"),
    });
    if (!resp.ok) throw new Error(`Audit export failed (${resp.status})`);
    const verified = resp.headers.get("X-Audit-Chain-Verified") === "true";
    const exportedCount = resp.headers.get("X-Audit-Exported-Count") ?? "0";
    const payloadSha256 = resp.headers.get("X-Audit-Payload-SHA256") ?? "";
    const blob = await resp.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "pulsetrace-audit-export.ndjson";
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
    return { verified, exportedCount, payloadSha256 };
  },
  platformHealth: () => apiGet<Record<string, any>>("/api/v1/platform/health"),
  platformSelfCheck: () => apiPost<Record<string, any>>("/api/v1/platform/self-check"),

  simulationStatus: () =>
    apiGet<{ active_run: SimulationRunItem | null; history: SimulationRunItem[] }>("/api/v1/simulation/status"),
  simulationStart: (payload: Record<string, unknown>) =>
    apiPost<SimulationRunItem>("/api/v1/simulation/start", payload),
  simulationPause: () => apiPost<SimulationRunItem>("/api/v1/simulation/pause"),
  simulationResume: () => apiPost<SimulationRunItem>("/api/v1/simulation/resume"),
  simulationStop: () => apiPost<SimulationRunItem>("/api/v1/simulation/stop"),
  simulationReset: () =>
    apiPost<{ stopped_runs: number; cleared_faults: number }>("/api/v1/simulation/reset"),

  faultCatalog: () => apiGet<FaultCatalogResponse>("/api/v1/faults/catalog"),
  faults: (activeOnly = false) =>
    apiGet<FaultInjectionItem[]>(`/api/v1/faults?active_only=${activeOnly}`),
  injectFault: (payload: {
    target_service: string;
    fault_type: string;
    intensity: number;
    ttl_seconds: number;
    experiment_id?: string;
  }) =>
    apiPost<{
      fault: FaultInjectionItem;
      delivered_to_service: boolean;
      delivery_error: string | null;
    }>("/api/v1/faults/inject", payload),
  deactivateFault: (faultId: string) =>
    apiPost<FaultInjectionItem>(`/api/v1/faults/${encodeURIComponent(faultId)}/deactivate`),
  resetAllFaults: () => apiPost<{ deactivated_count: number }>("/api/v1/faults/reset-all"),

  alerts: () => apiGet<AlertItem[]>("/api/v1/incidents/alerts"),
  runDetection: (recentMinutes = 5) =>
    apiPost<{
      anomalies_detected: number;
      alerts: Array<{ alert_key: string; source_service?: string; incident_key: string }>;
      incident_keys: string[];
    }>(
      `/api/v1/incidents/detect?recent_minutes=${recentMinutes}`
    ),
  incidents: (status?: string) =>
    apiGet<IncidentItem[]>(
      `/api/v1/incidents${status ? `?status=${encodeURIComponent(status)}` : ""}`
    ),
  incidentDetail: (key: string) =>
    apiGet<IncidentDetailResponse>(`/api/v1/incidents/${encodeURIComponent(key)}`),
  transitionIncident: (
    key: string,
    payload: {
      to_status: string;
      actor?: string;
      assigned_team?: string;
      assigned_to?: string;
      note?: string;
      resolution_summary?: string;
    }
  ) => apiPost<IncidentItem>(`/api/v1/incidents/${encodeURIComponent(key)}/transition`, payload),
  commentIncident: (key: string, body: string, author = "sre@northstar.sim") =>
    apiPost(`/api/v1/incidents/${encodeURIComponent(key)}/comments`, { author, body }),
  reanalyzeIncident: (key: string) =>
    apiPost<IncidentItem>(`/api/v1/incidents/${encodeURIComponent(key)}/reanalyze`),

  experiments: () => apiGet<ExperimentItem[]>("/api/v1/experiments"),
  startExperimentWithFault: (payload: {
    scenario_code: string;
    target_service: string;
    fault_type: string;
    intensity: number;
    ttl_seconds: number;
  }) =>
    apiPost<{
      experiment_id: string;
      scenario_code: string;
      fault_id: string;
      delivered_to_service: boolean;
    }>("/api/v1/experiments/start-with-fault", payload),
  recoverExperiment: (experimentId: string, incidentKey?: string) =>
    apiPost(
      `/api/v1/experiments/${encodeURIComponent(experimentId)}/recover${incidentKey ? `?incident_key=${encodeURIComponent(incidentKey)}` : ""}`
    ),
  evaluateExperiment: (experimentId: string, incidentKey?: string) =>
    apiPost<Record<string, unknown>>(
      `/api/v1/experiments/${encodeURIComponent(experimentId)}/evaluate`,
      { incident_key: incidentKey ?? null }
    ),

  // Auth & RBAC
  authStatus: () =>
    apiGet<{ bootstrap_required: boolean; supported_roles: string[] }>("/api/v1/auth/status"),
  authBootstrap: (payload: { email_synthetic: string; password: string }) =>
    apiPost<{ access_token: string; expires_at: string; user: AuthUserProfile }>(
      "/api/v1/auth/bootstrap",
      payload
    ),
  authLogin: (payload: { email_synthetic: string; password: string }) =>
    apiPost<{ access_token: string; expires_at: string; user: AuthUserProfile }>(
      "/api/v1/auth/login",
      payload
    ),
  authGuestDemo: () =>
    apiPost<{ access_token: string; expires_at: string; user: AuthUserProfile }>(
      "/api/v1/auth/guest-demo"
    ),
  authLogout: () => apiPost<{ logged_out: boolean }>("/api/v1/auth/logout"),
  authChangePassword: (payload: { current_password: string; new_password: string }) =>
    apiPost<{
      access_token: string;
      expires_at: string;
      revoked_prior_sessions: number;
      user: AuthUserProfile;
    }>("/api/v1/auth/change-password", payload),
  authRotateSession: () =>
    apiPost<{ access_token: string; expires_at: string; user: AuthUserProfile }>(
      "/api/v1/auth/rotate-session"
    ),
  authMe: (dispatchExpiry = true) => apiGet<AuthUserProfile>("/api/v1/auth/me", dispatchExpiry),
  authUsers: () => apiGet<AuthUserProfile[]>("/api/v1/auth/users"),
  authCreateUser: (payload: {
    email_synthetic: string;
    display_name: string;
    role: string;
    password: string;
  }) => apiPost<AuthUserProfile>("/api/v1/auth/users", payload),
  authUpdateUser: (id: number, payload: { role?: string; is_active?: boolean }) =>
    apiPatch<AuthUserProfile>(`/api/v1/auth/users/${id}`, payload),

  // Scenarios & Benchmarks
  scenarios: (params?: { category?: string; execution_status?: string; compound_only?: boolean; search?: string }) => {
    const sp = new URLSearchParams();
    if (params?.category) sp.set("category", params.category);
    if (params?.execution_status) sp.set("execution_status", params.execution_status);
    if (params?.compound_only) sp.set("compound_only", "true");
    if (params?.search) sp.set("search", params.search);
    const qs = sp.toString();
    return apiGet<{
      version: string;
      categories: string[];
      total_in_catalogue: number;
      executable_count: number;
      documented_only_count: number;
      compound_count: number;
      filtered_count: number;
      scenarios: ScenarioDefinitionItem[];
    }>(`/api/v1/scenarios${qs ? `?${qs}` : ""}`);
  },
  executeScenario: (scenarioId: string, payload?: { intensity_override?: number; ttl_seconds?: number }) =>
    apiPost<{
      experiment_id: string;
      scenario_id: string;
      compound: boolean;
      injected_faults: Array<Record<string, unknown>>;
    }>(`/api/v1/scenarios/${encodeURIComponent(scenarioId)}/execute`, payload ?? {}),
  benchmarks: () => apiGet<Array<{ benchmark_key: string; seed: number; status: string; summary: Record<string, unknown>; report_markdown: string; created_at: string }>>("/api/v1/benchmarks"),
  runBenchmark: (seed = 42, include_compound = true, suite: "v1" | "v2" | "v3" = "v3") =>
    apiPost<{ benchmark_key: string; seed: number; status: string; summary: Record<string, unknown>; report_markdown: string; created_at: string }>("/api/v1/benchmarks/run", { suite, seed, include_compound }),

  // Problem, Change, Runbook, SLO Management
  problems: (status?: string) =>
    apiGet<ProblemRecordItem[]>(`/api/v1/problems${status ? `?status=${encodeURIComponent(status)}` : ""}`),
  createProblem: (payload: Record<string, unknown>) =>
    apiPost<ProblemRecordItem>("/api/v1/problems", payload),
  updateProblem: (problemKey: string, payload: Record<string, unknown>) =>
    apiPatch<ProblemRecordItem>(`/api/v1/problems/${encodeURIComponent(problemKey)}`, payload),

  changes: (status?: string) =>
    apiGet<ChangeRequestItem[]>(`/api/v1/changes${status ? `?status=${encodeURIComponent(status)}` : ""}`),
  createChange: (payload: Record<string, unknown>) =>
    apiPost<ChangeRequestItem>("/api/v1/changes", payload),
  approveChange: (changeKey: string) =>
    apiPost<ChangeRequestItem>(`/api/v1/changes/${encodeURIComponent(changeKey)}/approve`),
  deployChange: (changeKey: string, linked_incident_keys: string[] = []) =>
    apiPost<ChangeRequestItem>(`/api/v1/changes/${encodeURIComponent(changeKey)}/deploy`, {
      linked_incident_keys,
    }),
  rollbackChange: (changeKey: string) =>
    apiPost<ChangeRequestItem>(`/api/v1/changes/${encodeURIComponent(changeKey)}/rollback`),

  runbookActions: () =>
    apiGet<{ allowlisted_actions: Record<string, { label: string; mutating: boolean; description: string }> }>("/api/v1/runbooks/actions"),
  runbooks: () => apiGet<{ runbooks: RunbookDocItem[]; executions: RunbookExecItem[] }>("/api/v1/runbooks"),
  createRunbook: (payload: Record<string, unknown>) =>
    apiPost<RunbookDocItem>("/api/v1/runbooks", payload),
  executeRunbook: (runbookKey: string, incidentKey?: string) =>
    apiPost<RunbookExecItem>(`/api/v1/runbooks/${encodeURIComponent(runbookKey)}/execute`, {
      incident_key: incidentKey ?? null,
    }),
  approveRunbookExecution: (executionKey: string) =>
    apiPost<RunbookExecItem>(
      `/api/v1/runbooks/executions/${encodeURIComponent(executionKey)}/approve`
    ),

  slos: () => apiGet<SLOEvaluationItem[]>("/api/v1/slos"),
  createSlo: (payload: Record<string, unknown>) => apiPost<SLOEvaluationItem>("/api/v1/slos", payload),

  // Analytics & CSV Export
  analyticsSummary: (params?: Record<string, string | number | undefined>) => {
    const sp = new URLSearchParams();
    for (const [k, v] of Object.entries(params ?? {})) {
      if (v !== undefined && v !== "") sp.set(k, String(v));
    }
    const qs = sp.toString();
    return apiGet<Record<string, unknown>>(`/api/v1/analytics/summary${qs ? `?${qs}` : ""}`);
  },
  downloadAnalyticsCsv: async (windowDays = 30): Promise<void> => {
    const resp = await fetch(`${API_BASE}/api/v1/analytics/export.csv?window_days=${windowDays}`, {
      credentials: "include",
      headers: buildHeaders("GET"),
    });
    if (!resp.ok) throw new Error(`CSV download failed (${resp.status})`);
    const blob = await resp.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "pulsetrace-analytics.csv";
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  },

  // PulseQL & AI Assistant
  pulseqlSchema: () =>
    apiGet<{
      version: string;
      provider_status: {
        ai_provider: string;
        ai_model: string;
        external_llm_configured: boolean;
        mode: string;
        max_expression_depth: number;
        max_rows: number;
        query_timeout_seconds: number;
      };
      entities: Record<string, { columns: string[]; default_fields: string[]; supports_time_window: boolean }>;
    }>("/api/v1/pulseql/schema"),
  pulseqlExecute: (payload: { query_text?: string; spec?: Record<string, unknown> }) =>
    apiPost<{
      query_key: string;
      entity: string;
      ast: Record<string, unknown>;
      complexity: { depth: number; predicates: number };
      generated_sql: string;
      row_count: number;
      execution_ms: number;
      rows: Array<Record<string, unknown>>;
    }>("/api/v1/pulseql/execute", payload),
  pulseqlHistory: () =>
    apiGet<Array<Record<string, unknown>>>("/api/v1/pulseql/history"),
  aiInvestigate: (question: string, incidentKey?: string) =>
    apiPost<Record<string, unknown>>("/api/v1/ai/investigate", {
      question,
      incident_key: incidentKey ?? null,
    }),
  aiProposals: () => apiGet<Array<Record<string, unknown>>>("/api/v1/ai/proposals"),
  aiDecideProposal: (proposalKey: string, decision: "APPROVE" | "REJECT") =>
    apiPost<Record<string, unknown>>(
      `/api/v1/ai/proposals/${encodeURIComponent(proposalKey)}/decide`,
      { decision }
    ),
};
