from __future__ import annotations

from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

Role = Literal["employee", "admin", "hr_admin", "ceo"]
Region = Literal["IN", "US", "SG", "UK", "DE", "FR", "NL", "CA", "AU", "JP", "AE", "BR", "ZA", "PH", "GLOBAL"]
NON_GLOBAL_REGION = Literal["IN", "US", "SG", "UK", "DE", "FR", "NL", "CA", "AU", "JP", "AE", "BR", "ZA", "PH"]


def _bcrypt_safe_password(value: str) -> str:
    """bcrypt only consumes 72 bytes; reject longer inputs instead of truncating."""
    if len(value.encode("utf-8")) > 72:
        raise ValueError("Password must be at most 72 bytes.")
    return value


# --------------------------------------------------------------------------- users
class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    name: str
    email: str | None = None
    role: Role
    region: Region
    department: str
    tenure_months: int
    is_active: bool = True
    last_login_at: datetime | None = None


class LoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=1, max_length=256)

    @field_validator("email")
    @classmethod
    def _clean_email(cls, value: str) -> str:
        value = value.strip().lower()
        if "@" not in value:
            raise ValueError("Enter a valid email address.")
        return value

    @field_validator("password")
    @classmethod
    def _password_length(cls, value: str) -> str:
        return _bcrypt_safe_password(value)


class RegisterRequest(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=8, max_length=256)
    region: NON_GLOBAL_REGION
    department: str = Field(default="General", min_length=2, max_length=80)
    invite_code: str | None = Field(default=None, max_length=128)

    @field_validator("email")
    @classmethod
    def _clean_email(cls, value: str) -> str:
        value = value.strip().lower()
        if "@" not in value:
            raise ValueError("Enter a valid email address.")
        return value

    @field_validator("name", "department")
    @classmethod
    def _clean_text(cls, value: str) -> str:
        return " ".join(value.split())

    @field_validator("password")
    @classmethod
    def _password_length(cls, value: str) -> str:
        return _bcrypt_safe_password(value)


class UserCreate(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=8, max_length=256)
    role: Role = "employee"
    region: Region
    department: str = Field(default="General", min_length=2, max_length=80)
    tenure_months: int = Field(default=0, ge=0, le=720)

    @field_validator("email")
    @classmethod
    def _clean_email(cls, value: str) -> str:
        value = value.strip().lower()
        if "@" not in value:
            raise ValueError("Enter a valid email address.")
        return value

    @field_validator("password")
    @classmethod
    def _password_length(cls, value: str) -> str:
        return _bcrypt_safe_password(value)


class UserUpdate(BaseModel):
    role: Role | None = None
    region: Region | None = None
    department: str | None = Field(default=None, min_length=2, max_length=80)
    is_active: bool | None = None


class TokenOut(BaseModel):
    """Login response.

    ``access_token`` is returned for non-browser API clients. Browsers also get
    an HttpOnly session cookie plus a readable CSRF token; the UI never stores
    the access token in localStorage.
    """

    access_token: str = ""
    token_type: Literal["bearer"] = "bearer"
    expires_in: int
    user: UserOut
    csrf_token: str | None = None


# ----------------------------------------------------------------------- citations
class CitationOut(BaseModel):
    id: int
    chunk_id: str
    document_id: str
    title: str
    section: str | None = None
    page: int | None = None
    version: str
    effective_date: str | None = None
    region: str
    snippet: str
    source_type: Literal["internal"] = "internal"


class WebCitationOut(BaseModel):
    id: int
    title: str
    url: str
    domain: str
    snippet: str
    retrieved_at: str
    source_type: Literal["web"] = "web"


# ------------------------------------------------------------------------- agent
class SufficiencyOut(BaseModel):
    score: float
    label: Literal["HIGH", "MEDIUM", "LOW"]
    coverage: float
    confidence: float
    authority: float
    contradiction_penalty: float = 0.0
    threshold: float
    explanation: str
    evidence_ids: list[str] = Field(default_factory=list)
    missing_terms: list[str] = Field(default_factory=list)
    contradiction: bool = False


class DecisionOut(BaseModel):
    action: str
    status: str
    reason: str
    requires_escalation: bool = False


class TraceEventOut(BaseModel):
    stage: str
    status: str
    summary: str
    duration_ms: int = 0
    detail: dict[str, Any] | None = None


class TraceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    created_at: datetime
    user_id: str
    user_role: str
    user_region: str
    department: str
    question: str
    normalized_query: str
    topic: str
    intent: str
    detected_region: str | None = None
    status: str
    decision: str
    decision_reason: str
    source: str = "internal"
    topic_classification: str = "hr"
    topic_confidence: float = 0.0
    topic_reason: str = ""
    guardrail_action: str = "allow"
    security_flags: list[str] = Field(default_factory=list)
    conversation_id: str | None = None
    message_id: str | None = None
    sufficiency_score: float
    coverage: float
    confidence: float
    authority: float
    contradiction_penalty: float
    threshold_used: float
    answer: str
    citations: list[CitationOut] = Field(default_factory=list)
    web_citations: list[WebCitationOut] = Field(default_factory=list)
    evidence: list[dict[str, Any]] = Field(default_factory=list)
    events: list[TraceEventOut] = Field(default_factory=list)
    timings: dict[str, Any] = Field(default_factory=dict)
    web_used: bool
    web_status: str
    re_retrieval: bool
    escalation_id: str | None = None
    latency_ms: int
    feedback_helpful: bool | None = None
    feedback_comment: str | None = None


class TraceListItem(BaseModel):
    id: str
    created_at: datetime
    user_id: str
    user_role: str
    user_region: str
    question: str
    topic: str
    status: str
    decision: str
    source: str = "internal"
    topic_classification: str = "hr"
    conversation_id: str | None = None
    sufficiency_score: float
    threshold_used: float
    web_used: bool
    escalation_id: str | None = None
    latency_ms: int


# -------------------------------------------------------------------------- chat
class ChatRequest(BaseModel):
    question: str = Field(min_length=2, max_length=2000)
    conversation_id: str | None = Field(default=None, max_length=36)

    @field_validator("question")
    @classmethod
    def _clean(cls, value: str) -> str:
        value = " ".join(value.split())
        if not value:
            raise ValueError("question must not be blank")
        return value


class ChatResponse(BaseModel):
    trace_id: str
    status: str
    answer: str
    # Additive, stable response contract. Existing fields remain unchanged.
    source: str = "internal"
    query: str = ""
    trace: list[TraceEventOut] = Field(default_factory=list)
    citations: list[CitationOut] = Field(default_factory=list)
    web_citations: list[WebCitationOut] = Field(default_factory=list)
    sufficiency: SufficiencyOut
    decision: DecisionOut
    events: list[TraceEventOut] = Field(default_factory=list)
    timings: dict[str, Any] = Field(default_factory=dict)
    latency_ms: int
    escalation: "EscalationOut | None" = None
    warnings: list[str] = Field(default_factory=list)
    clarification: str | None = None
    topic_classification: str | None = None
    topic_confidence: float | None = None
    topic_reason: str | None = None
    guardrail_action: str | None = None
    security_flags: list[str] = Field(default_factory=list)
    conversation_id: str | None = None
    message_id: str | None = None
    demo_notice: str = "Synthetic demo content — not a real employer policy."


# --------------------------------------------------------------------- documents
class DocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    title: str
    filename: str
    doc_type: str
    region: str
    access_role: str
    version: str
    effective_date: date | None = None
    status: str
    is_synthetic: bool
    source_note: str
    size_bytes: int
    chunk_count: int
    embedding_model: str
    error: str | None = None
    created_at: datetime
    updated_at: datetime


class DocumentUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=2, max_length=240)
    status: Literal["active", "inactive"] | None = None
    version: str | None = Field(default=None, min_length=1, max_length=24)
    effective_date: date | None = None
    region: Region | None = None
    access_role: Role | None = None


# ------------------------------------------------------------------- escalations
class EscalationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    trace_id: str
    user_id: str
    question: str
    reason: str
    category: str
    status: str
    resolution_note: str | None = None
    assigned_to: str | None = None
    created_at: datetime
    updated_at: datetime


class EscalationUpdate(BaseModel):
    status: Literal["pending", "in_review", "resolved"]
    resolution_note: str | None = Field(default=None, max_length=2000)
    assigned_to: str | None = Field(default=None, max_length=120)


# ---------------------------------------------------------------------- settings
class ProviderStatus(BaseModel):
    name: str
    configured: bool
    detail: str
    mode: str


class SettingsOut(BaseModel):
    sufficiency_threshold: float
    min_coverage_for_answer: float
    web_allowed_domains: list[str]
    sensitive_escalation_enabled: bool
    pii_redaction_enabled: bool
    providers: list[ProviderStatus]
    demo_mode: bool
    demo_notice: str
    note: str


class SettingsUpdate(BaseModel):
    sufficiency_threshold: float | None = Field(default=None, ge=0.0, le=1.0)
    min_coverage_for_answer: float | None = Field(default=None, ge=0.0, le=1.0)
    web_allowed_domains: list[str] | None = None
    sensitive_escalation_enabled: bool | None = None
    pii_redaction_enabled: bool | None = None


# ---------------------------------------------------------------------- feedback
class FeedbackRequest(BaseModel):
    trace_id: str
    helpful: bool
    comment: str | None = Field(default=None, max_length=1000)


class FeedbackOut(BaseModel):
    ok: bool
    trace_id: str


# ------------------------------------------------------------------ conversations
class MessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    conversation_id: str
    role: Literal["user", "assistant"]
    content: str
    status: str
    source: str | None = None
    citations: list[dict[str, Any]] = Field(default_factory=list)
    web_citations: list[dict[str, Any]] = Field(default_factory=list)
    trace_id: str | None = None
    meta: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime


class ConversationSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    title: str
    status: str
    created_at: datetime
    updated_at: datetime
    message_count: int = 0
    last_message_preview: str | None = None


class ConversationDetail(ConversationSummary):
    messages: list[MessageOut] = Field(default_factory=list)


class ConversationCreate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=160)


class ConversationUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=160)
    status: Literal["active", "archived"] | None = None


class ConversationListOut(BaseModel):
    conversations: list[ConversationSummary] = Field(default_factory=list)


# ------------------------------------------------------------------------- audit
class AuditEventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    created_at: datetime
    actor_user_id: str | None = None
    event_type: str
    outcome: str
    detail: dict[str, Any] = Field(default_factory=dict)


# --------------------------------------------------------------------- executive
class ExecutiveSummaryOut(BaseModel):
    """Aggregate-only executive view. Never contains individual questions/cases."""

    generated_at: datetime
    total_questions: int
    answered: int
    escalated: int
    refused: int
    other: int
    answered_rate: float
    avg_sufficiency: float
    avg_latency_ms: float
    by_status: dict[str, int] = Field(default_factory=dict)
    by_topic: dict[str, int] = Field(default_factory=dict)
    escalations_by_category: dict[str, int] = Field(default_factory=dict)
    escalations_by_status: dict[str, int] = Field(default_factory=dict)
    active_documents: int = 0
    active_users: int = 0


# ------------------------------------------------------------------------- misc
class HealthOut(BaseModel):
    status: str
    app: str
    version: str
    database: str
    documents: int
    active_documents: int
    chunks: int
    users: int
    demo_mode: bool
    threshold: float
    providers: dict[str, Any]
    registration_enabled: bool = False
    registration_requires_invite: bool = False


class TraceSummaryOut(BaseModel):
    total: int
    answered_internal: int
    answered_partial: int
    answered_web: int
    needs_hr_review: int
    insufficient_evidence: int
    error: int
    web_assisted: int
    avg_sufficiency: float
    avg_latency_ms: float


class AuditSummaryOut(BaseModel):
    traces: TraceSummaryOut
    escalations: dict[str, int]


ChatResponse.model_rebuild()
