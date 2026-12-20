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
    planned_modules: Record<string, string>;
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
  actor_type: string;
  actor_id: string;
  action: string;
  resource_type: string;
  resource_id: string;
  request_id: string | null;
  details_json: Record<string, unknown>;
  occurred_at: string;
}

const API_BASE = (import.meta.env.VITE_API_BASE_URL as string | undefined) ?? "http://127.0.0.1:8000";

export { API_BASE };

async function handleResp<T>(resp: Response): Promise<T> {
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

async function apiGet<T>(path: string): Promise<T> {
  const resp = await fetch(`${API_BASE}${path}`);
  return handleResp<T>(resp);
}

async function apiPost<T>(path: string, body?: unknown): Promise<T> {
  const resp = await fetch(`${API_BASE}${path}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: body !== undefined ? JSON.stringify(body) : undefined,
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
  rca_summary: {
    observed_facts?: string[];
    derived_findings?: string[];
    suspected_causes?: Array<{
      rank: number;
      service: string;
      cause_category: string;
      confidence_score: number;
      summary: string;
      evidence: string[];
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
  integrationMessages: () => apiGet<IntegrationMessageItem[]>("/api/v1/integrations/messages?limit=100"),
  jobRuns: () => apiGet<JobRunItem[]>("/api/v1/jobs/runs?limit=100"),
  auditEvents: () => apiGet<AuditEvent[]>("/api/v1/audit/events?limit=100"),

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
    apiPost<{ anomalies_detected: number; incident_keys: string[] }>(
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
};
