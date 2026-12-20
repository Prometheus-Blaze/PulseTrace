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

async function apiGet<T>(path: string): Promise<T> {
  const resp = await fetch(`${API_BASE}${path}`);
  if (!resp.ok) {
    let message = `Request failed (${resp.status})`;
    try {
      const body = (await resp.json()) as { error?: { message?: string } };
      if (body.error?.message) message = body.error.message;
    } catch {
      // keep default message
    }
    throw new Error(message);
  }
  return (await resp.json()) as T;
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
  integrationMessages: () => apiGet<IntegrationMessageItem[]>("/api/v1/integrations/messages?limit=100"),
  jobRuns: () => apiGet<JobRunItem[]>("/api/v1/jobs/runs?limit=100"),
  auditEvents: () => apiGet<AuditEvent[]>("/api/v1/audit/events?limit=100"),
};
