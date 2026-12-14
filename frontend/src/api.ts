/** Typed API client. Auth uses an HttpOnly session cookie plus a CSRF header. */

export type Role = "employee" | "admin" | "hr_admin" | "ceo";
export type Region =
  | "IN"
  | "US"
  | "SG"
  | "UK"
  | "DE"
  | "FR"
  | "NL"
  | "CA"
  | "AU"
  | "JP"
  | "AE"
  | "BR"
  | "ZA"
  | "PH"
  | "GLOBAL";

export const REGIONS: Region[] = [
  "IN",
  "US",
  "SG",
  "UK",
  "DE",
  "FR",
  "NL",
  "CA",
  "AU",
  "JP",
  "AE",
  "BR",
  "ZA",
  "PH",
  "GLOBAL",
];

export interface User {
  id: string;
  name: string;
  email: string | null;
  role: Role;
  region: Region;
  department: string;
  tenure_months: number;
  is_active: boolean;
  last_login_at: string | null;
}

export interface AuthResponse {
  access_token: string;
  token_type: "bearer";
  expires_in: number;
  user: User;
  csrf_token: string | null;
}

export interface LoginPayload {
  email: string;
  password: string;
}

export interface RegisterPayload {
  name: string;
  email: string;
  password: string;
  region: Exclude<Region, "GLOBAL">;
  department: string;
  invite_code?: string;
}

export interface UserCreatePayload {
  name: string;
  email: string;
  password: string;
  role: Role;
  region: Region;
  department: string;
  tenure_months?: number;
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
  source: string;
  query: string;
  trace: TraceEvent[];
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
  topic_classification: string | null;
  topic_confidence: number | null;
  topic_reason: string | null;
  guardrail_action: string | null;
  security_flags: string[];
  conversation_id: string | null;
  message_id: string | null;
  demo_notice: string;
}

export interface ConversationSummary {
  id: string;
  title: string;
  status: "active" | "archived";
  created_at: string;
  updated_at: string;
  message_count: number;
  last_message_preview: string | null;
}

export interface ConversationMessage {
  id: string;
  conversation_id: string;
  role: "user" | "assistant";
  content: string;
  status: string;
  source: string | null;
  citations: Citation[];
  web_citations: WebCitation[];
  trace_id: string | null;
  meta: Record<string, unknown>;
  created_at: string;
}

export interface ConversationDetail extends ConversationSummary {
  messages: ConversationMessage[];
}

export interface ExecutiveSummary {
  generated_at: string;
  total_questions: number;
  answered: number;
  escalated: number;
  refused: number;
  other: number;
  answered_rate: number;
  avg_sufficiency: number;
  avg_latency_ms: number;
  by_status: Record<string, number>;
  by_topic: Record<string, number>;
  escalations_by_category: Record<string, number>;
  escalations_by_status: Record<string, number>;
  active_documents: number;
  active_users: number;
}

export interface AuditEvent {
  id: string;
  created_at: string;
  actor_user_id: string | null;
  event_type: string;
  outcome: string;
  detail: Record<string, unknown>;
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
  source: string;
  topic_classification: string;
  conversation_id: string | null;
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
  topic_confidence: number;
  topic_reason: string;
  guardrail_action: string;
  security_flags: string[];
  message_id: string | null;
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
  registration_enabled: boolean;
  registration_requires_invite: boolean;
}

export class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
}

const BASE = import.meta.env.VITE_API_BASE ?? "";
const CSRF_COOKIE = "hr_copilot_csrf";

function readCookie(name: string): string | null {
  const match = document.cookie.match(new RegExp(`(?:^|; )${name.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}=([^;]*)`));
  return match ? decodeURIComponent(match[1]) : null;
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  const method = (init.method ?? "GET").toUpperCase();
  // Double-submit CSRF: only the readable CSRF cookie is sent as a header. The
  // session token itself is HttpOnly and never touched by JavaScript.
  if (method !== "GET" && method !== "HEAD") {
    const csrf = readCookie(CSRF_COOKIE);
    if (csrf) headers.set("X-CSRF-Token", csrf);
  }
  if (init.body && !(init.body instanceof FormData)) {
    headers.set("Content-Type", "application/json");
  }
  const response = await fetch(`${BASE}${path}`, {
    ...init,
    headers,
    credentials: "include",
  });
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
  health: () => request<Health>("/api/health"),

  login: (payload: LoginPayload) =>
    request<AuthResponse>("/api/auth/login", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  register: (payload: RegisterPayload) =>
    request<AuthResponse>("/api/auth/register", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  me: () => request<User>("/api/auth/me"),
  logout: () => request<{ ok: boolean }>("/api/auth/logout", { method: "POST" }),

  users: () => request<User[]>("/api/users"),
  createUser: (payload: UserCreatePayload) =>
    request<User>("/api/users", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  audit: (limit = 100) => request<AuditEvent[]>(`/api/audit?limit=${limit}`),

  chat: (question: string, conversationId?: string | null) =>
    request<ChatResponse>("/api/chat", {
      method: "POST",
      body: JSON.stringify({
        question,
        ...(conversationId ? { conversation_id: conversationId } : {}),
      }),
    }),
  chatHistory: () => request<Trace[]>("/api/chat/history"),
  hideChatHistory: (traceId: string) =>
    request<void>(`/api/chat/history/${traceId}`, { method: "DELETE" }),
  feedback: (traceId: string, helpful: boolean, comment?: string) =>
    request<{ ok: boolean; trace_id: string }>("/api/feedback", {
      method: "POST",
      body: JSON.stringify({ trace_id: traceId, helpful, comment }),
    }),

  conversations: () => request<{ conversations: ConversationSummary[] }>("/api/conversations"),
  conversation: (id: string) => request<ConversationDetail>(`/api/conversations/${id}`),
  createConversation: (title?: string) =>
    request<ConversationSummary>("/api/conversations", {
      method: "POST",
      body: JSON.stringify(title ? { title } : {}),
    }),
  updateConversation: (id: string, patch: { title?: string; status?: "active" | "archived" }) =>
    request<ConversationSummary>(`/api/conversations/${id}`, {
      method: "PATCH",
      body: JSON.stringify(patch),
    }),
  deleteConversation: (id: string) =>
    request<void>(`/api/conversations/${id}`, { method: "DELETE" }),

  executiveSummary: () => request<ExecutiveSummary>("/api/executive/summary"),

  documents: () => request<DocumentRecord[]>("/api/documents"),
  uploadDocument: (form: FormData) =>
    request<DocumentRecord>("/api/documents/upload", { method: "POST", body: form }),
  reindexDocument: (id: string) =>
    request<DocumentRecord>(`/api/documents/${id}/reindex`, { method: "POST" }),
  updateDocument: (
    id: string,
    patch: Partial<Pick<DocumentRecord, "title" | "status" | "version" | "effective_date" | "region" | "access_role">>,
  ) =>
    request<DocumentRecord>(`/api/documents/${id}`, {
      method: "PATCH",
      body: JSON.stringify(patch),
    }),
  deleteDocument: (id: string) =>
    request<{ ok: boolean; id: string }>(`/api/documents/${id}`, { method: "DELETE" }),

  traces: (params: Record<string, string> = {}) => {
    const query = new URLSearchParams(params).toString();
    return request<TraceListItem[]>(`/api/traces${query ? `?${query}` : ""}`);
  },
  traceSummary: () => request<AuditSummary>("/api/traces/summary"),
  trace: (traceId: string) => request<Trace>(`/api/traces/${traceId}`),

  escalations: (status?: string) =>
    request<Escalation[]>(`/api/escalations${status ? `?status=${status}` : ""}`),
  updateEscalation: (
    id: string,
    patch: { status: "pending" | "in_review" | "resolved"; resolution_note?: string; assigned_to?: string },
  ) =>
    request<Escalation>(`/api/escalations/${id}`, {
      method: "PATCH",
      body: JSON.stringify(patch),
    }),

  settings: () => request<AppSettings>("/api/settings"),
  updateSettings: (
    patch: Partial<Pick<AppSettings, "sufficiency_threshold" | "min_coverage_for_answer" | "web_allowed_domains" | "sensitive_escalation_enabled" | "pii_redaction_enabled">>,
  ) =>
    request<AppSettings>("/api/settings", {
      method: "PATCH",
      body: JSON.stringify(patch),
    }),
};

export const roleLabel: Record<Role, string> = {
  employee: "Employee",
  admin: "Admin",
  hr_admin: "HR Admin",
  ceo: "CEO",
};

export const statusLabel: Record<string, string> = {
  answered_internal: "Answered",
  answered_partial: "Partial answer",
  answered_web: "Web-assisted",
  answered_generic: "Assistant",
  greeted: "Greeting",
  refused_off_topic: "Outside HR scope",
  refused_security: "Blocked",
  clarification_needed: "Clarification",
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
    case "greeted":
      return "teal";
    case "clarification_needed":
      return "amber";
    case "refused_off_topic":
    case "refused_security":
      return "red";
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
