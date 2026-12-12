/** Typed API client. Every authenticated call sends the demo identity header. */

export type Role = "employee" | "manager" | "hr_admin";
export type Region = "IN" | "US" | "SG" | "UK" | "GLOBAL";

export interface DemoUser {
  id: string;
  name: string;
  role: Role;
  region: Region;
  department: string;
  tenure_months: number;
}

export interface Citation {
  id: number;
  chunk_id: string;
  document_id: string;
  title: string;
  section: string | null;
  page: number | null;
  version: string;
  effective_date: string | null;
  region: string;
  snippet: string;
  source_type: "internal";
}

export interface WebCitation {
  id: number;
  title: string;
  url: string;
  domain: string;
  snippet: string;
  retrieved_at: string;
  source_type: "web";
}

export interface Sufficiency {
  score: number;
  label: "HIGH" | "MEDIUM" | "LOW";
  coverage: number;
  confidence: number;
  authority: number;
  contradiction_penalty: number;
  threshold: number;
  explanation: string;
  evidence_ids: string[];
  missing_terms: string[];
  contradiction: boolean;
}

export interface Decision {
  action: string;
  status: string;
  reason: string;
  requires_escalation: boolean;
}

export interface TraceEvent {
  stage: string;
  status: string;
  summary: string;
  duration_ms: number;
  detail: Record<string, unknown> | null;
}

export interface TraceEvidence {
  chunk_id: string;
  document_id: string;
  title: string;
  section: string | null;
  page?: number | null;
  region: string;
  version?: string;
  effective_date?: string | null;
  access_role?: string;
  bm25_score?: number;
  vector_score?: number;
  rrf_score?: number;
  term_coverage?: number;
  snippet?: string;
}

export interface Escalation {
  id: string;
  trace_id: string;
  user_id: string;
  question: string;
  reason: string;
  category: string;
  status: "pending" | "in_review" | "resolved";
  resolution_note: string | null;
  assigned_to: string | null;
  created_at: string;
  updated_at: string;
}

export interface ChatResponse {
  trace_id: string;
  status: string;
  answer: string;
  citations: Citation[];
  web_citations: WebCitation[];
  sufficiency: Sufficiency;
  decision: Decision;
  events: TraceEvent[];
  timings: Record<string, number>;
  latency_ms: number;
  escalation: Escalation | null;
  warnings: string[];
  clarification: string | null;
  demo_notice: string;
}

export interface DocumentRecord {
  id: string;
  title: string;
  filename: string;
  doc_type: string;
  region: string;
  access_role: string;
  version: string;
  effective_date: string | null;
  status: "active" | "inactive";
  is_synthetic: boolean;
  source_note: string;
  size_bytes: number;
  chunk_count: number;
  embedding_model: string;
  error: string | null;
  created_at: string;
  updated_at: string;
}

export interface TraceListItem {
  id: string;
  created_at: string;
  user_id: string;
  user_role: string;
  user_region: string;
  question: string;
  topic: string;
  status: string;
  decision: string;
  sufficiency_score: number;
  threshold_used: number;
  web_used: boolean;
  escalation_id: string | null;
  latency_ms: number;
}

export interface Trace extends TraceListItem {
  department: string;
  normalized_query: string;
  intent: string;
  detected_region: string | null;
  decision_reason: string;
  coverage: number;
  confidence: number;
  authority: number;
  contradiction_penalty: number;
  answer: string;
  citations: Citation[];
  web_citations: WebCitation[];
  evidence: TraceEvidence[];
  events: TraceEvent[];
  timings: Record<string, number>;
  web_status: string;
  re_retrieval: boolean;
  feedback_helpful: boolean | null;
  feedback_comment: string | null;
}

export interface TraceSummary {
  total: number;
  answered_internal: number;
  answered_partial: number;
  answered_web: number;
  needs_hr_review: number;
  insufficient_evidence: number;
  error: number;
  web_assisted: number;
  avg_sufficiency: number;
  avg_latency_ms: number;
}

export interface AuditSummary {
  traces: TraceSummary;
  escalations: Record<string, number>;
}

export interface ProviderStatus {
  name: string;
  configured: boolean;
  detail: string;
  mode: string;
}

export interface AppSettings {
  sufficiency_threshold: number;
  min_coverage_for_answer: number;
  web_allowed_domains: string[];
  sensitive_escalation_enabled: boolean;
  pii_redaction_enabled: boolean;
  providers: ProviderStatus[];
  demo_mode: boolean;
  demo_notice: string;
  note: string;
}

export interface Health {
  status: string;
  app: string;
  version: string;
  database: string;
  documents: number;
  active_documents: number;
  chunks: number;
  users: number;
  demo_mode: boolean;
  threshold: number;
  providers: Record<string, { name: string; available: boolean; mode: string }>;
}

export class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
}

const BASE = import.meta.env.VITE_API_BASE ?? "";

async function request<T>(
  path: string,
  employeeId: string | null,
  init: RequestInit = {},
): Promise<T> {
  const headers = new Headers(init.headers);
  if (employeeId) headers.set("X-Employee-Id", employeeId);
  if (init.body && !(init.body instanceof FormData)) {
    headers.set("Content-Type", "application/json");
  }
  const response = await fetch(`${BASE}${path}`, { ...init, headers });
  if (!response.ok) {
    let detail = `Request failed (${response.status})`;
    try {
      const body = await response.json();
      if (typeof body.detail === "string") detail = body.detail;
      else if (Array.isArray(body.detail)) detail = body.detail.map((d: { msg?: string }) => d.msg).join(", ");
    } catch {
      /* non-JSON error body */
    }
    throw new ApiError(detail, response.status);
  }
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

export const api = {
  users: () => request<DemoUser[]>("/api/users", null),
  health: () => request<Health>("/api/health", null),

  chat: (employeeId: string, question: string) =>
    request<ChatResponse>("/api/chat", employeeId, {
      method: "POST",
      body: JSON.stringify({ question }),
    }),
  chatHistory: (employeeId: string) =>
    request<Trace[]>("/api/chat/history", employeeId),
  hideChatHistory: (employeeId: string, traceId: string) =>
    request<void>(`/api/chat/history/${traceId}`, employeeId, { method: "DELETE" }),
  feedback: (employeeId: string, traceId: string, helpful: boolean, comment?: string) =>
    request<{ ok: boolean; trace_id: string }>("/api/feedback", employeeId, {
      method: "POST",
      body: JSON.stringify({ trace_id: traceId, helpful, comment }),
    }),

  documents: (employeeId: string) => request<DocumentRecord[]>("/api/documents", employeeId),
  uploadDocument: (employeeId: string, form: FormData) =>
    request<DocumentRecord>("/api/documents/upload", employeeId, { method: "POST", body: form }),
  reindexDocument: (employeeId: string, id: string) =>
    request<DocumentRecord>(`/api/documents/${id}/reindex`, employeeId, { method: "POST" }),
  updateDocument: (
    employeeId: string,
    id: string,
    patch: Partial<Pick<DocumentRecord, "title" | "status" | "version" | "effective_date" | "region" | "access_role">>,
  ) =>
    request<DocumentRecord>(`/api/documents/${id}`, employeeId, {
      method: "PATCH",
      body: JSON.stringify(patch),
    }),
  deleteDocument: (employeeId: string, id: string) =>
    request<{ ok: boolean; id: string }>(`/api/documents/${id}`, employeeId, { method: "DELETE" }),

  traces: (employeeId: string, params: Record<string, string> = {}) => {
    const query = new URLSearchParams(params).toString();
    return request<TraceListItem[]>(`/api/traces${query ? `?${query}` : ""}`, employeeId);
  },
  traceSummary: (employeeId: string) => request<AuditSummary>("/api/traces/summary", employeeId),
  trace: (employeeId: string, traceId: string) => request<Trace>(`/api/traces/${traceId}`, employeeId),

  escalations: (employeeId: string, status?: string) =>
    request<Escalation[]>(`/api/escalations${status ? `?status=${status}` : ""}`, employeeId),
  updateEscalation: (
    employeeId: string,
    id: string,
    patch: { status: "pending" | "in_review" | "resolved"; resolution_note?: string; assigned_to?: string },
  ) =>
    request<Escalation>(`/api/escalations/${id}`, employeeId, {
      method: "PATCH",
      body: JSON.stringify(patch),
    }),

  settings: (employeeId: string) => request<AppSettings>("/api/settings", employeeId),
  updateSettings: (
    employeeId: string,
    patch: Partial<Pick<AppSettings, "sufficiency_threshold" | "min_coverage_for_answer" | "web_allowed_domains" | "sensitive_escalation_enabled" | "pii_redaction_enabled">>,
  ) =>
    request<AppSettings>("/api/settings", employeeId, {
      method: "PATCH",
      body: JSON.stringify(patch),
    }),
};

export const roleLabel: Record<Role, string> = {
  employee: "Employee",
  manager: "Manager",
  hr_admin: "HR Admin",
};

export const statusLabel: Record<string, string> = {
  answered_internal: "Answered",
  answered_partial: "Partial answer",
  answered_web: "Web-assisted",
  answered_generic: "Assistant",
  needs_hr_review: "HR review",
  insufficient_evidence: "Insufficient evidence",
  error: "Error",
};

export function statusTone(status: string): "green" | "amber" | "teal" | "violet" | "red" | "slate" {
  switch (status) {
    case "answered_internal":
      return "green";
    case "answered_partial":
      return "amber";
    case "answered_web":
      return "teal";
    case "answered_generic":
      return "green";
    case "needs_hr_review":
      return "violet";
    case "insufficient_evidence":
    case "error":
      return "red";
    default:
      return "slate";
  }
}

export function formatDate(value: string | null | undefined): string {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleString(undefined, {
    year: "numeric",
    month: "short",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function formatDay(value: string | null | undefined): string {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleDateString(undefined, { year: "numeric", month: "short", day: "2-digit" });
}

export function pct(value: number): string {
  return `${Math.round(value * 100)}%`;
}
