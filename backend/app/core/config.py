from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]
ROOT_DIR = BACKEND_DIR.parent
DATA_DIR = BACKEND_DIR / "data"
UPLOAD_DIR = DATA_DIR / "uploads"
DEMO_DOCS_DIR = BACKEND_DIR / "demo_docs"
DEFAULT_FRONTEND_DIST = ROOT_DIR / "frontend" / "dist"


class Settings(BaseSettings):
    """Environment-driven configuration.

    Values are read from process environment and an optional ``.env`` file in
    the repository root. No secret is ever required: the app boots in a fully
    functional demo mode without any provider credentials.
    """

    model_config = SettingsConfigDict(
        env_file=str(ROOT_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "Enterprise HR Copilot"
    environment: str = "local"
    log_level: str = "INFO"

    database_url: str = ""
    seed_demo_data: bool = True
    frontend_dist: str = str(DEFAULT_FRONTEND_DIST)

    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    demo_default_user_id: str = "u-1001"

    # Authentication. The demo identity header is intentionally disabled by
    # default and exists only for the seeded offline demo/test harness.
    allow_demo_identity_header: bool = False
    # Login-page account creation. New accounts are always Employees; an Admin
    # can promote them later. Set an invite code to restrict who may sign up.
    allow_self_registration: bool = True
    registration_invite_code: str = ""
    auth_session_hours: float = 12.0
    session_cookie_name: str = "hr_copilot_session"
    csrf_cookie_name: str = "hr_copilot_csrf"
    csrf_header_name: str = "X-CSRF-Token"
    cookie_secure: bool | None = None
    login_max_attempts: int = 5
    login_attempt_window_seconds: int = 300
    login_lockout_seconds: int = 900

    # One-time bootstrap (preferred over hardcoded production credentials).
    # Set these in the environment for the first start, then remove them.
    bootstrap_admin_email: str = ""
    bootstrap_admin_password: str = ""
    bootstrap_admin_name: str = "Bootstrap Admin"
    bootstrap_hr_email: str = ""
    bootstrap_hr_password: str = ""
    bootstrap_hr_name: str = "Bootstrap HR"

    # Retrieval / agent tuning
    sufficiency_threshold: float = 0.40
    min_coverage_for_answer: float = 0.35
    retrieval_top_k: int = 7
    max_upload_mb: float = 8.0

    # LLM provider: demo | openai | ollama
    llm_provider: str = "demo"
    llm_model: str = "gpt-4o-mini"
    llm_fallback_models: str = ""
    openai_base_url: str = "https://api.openai.com/v1"
    openai_api_key: str | None = None
    grok_base_url: str = "https://api.x.ai/v1"
    grok_api_key: str | None = None
    grok_model: str = "grok-3-mini"
    openrouter_http_referer: str = ""
    openrouter_app_title: str = ""
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "llama3.1"
    llm_timeout_seconds: float = 25.0

    # Embeddings: local | openai | sentence-transformers
    embedding_provider: str = "local"
    embedding_dim: int = 1024
    sentence_transformer_model: str = "sentence-transformers/all-MiniLM-L6-v2"
    openai_embedding_model: str = "text-embedding-3-small"
    embedding_model_override: str = ""

    # Web search: none | tavily | brave
    web_search_provider: str = "none"
    web_search_api_key: str | None = None
    web_allowed_domains: str = ""
    web_timeout_seconds: float = 8.0
    max_web_results: int = 3

    @property
    def resolved_database_url(self) -> str:
        if self.database_url:
            return self.database_url
        return f"sqlite:///{(DATA_DIR / 'hr_copilot.db').as_posix()}"

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def web_domain_list(self) -> list[str]:
        return [d.strip().lower() for d in self.web_allowed_domains.split(",") if d.strip()]

    @property
    def llm_fallback_list(self) -> list[str]:
        return [m.strip() for m in self.llm_fallback_models.split(",") if m.strip()]

    @property
    def embedding_model_name(self) -> str:
        if self.embedding_model_override:
            return self.embedding_model_override
        if self.embedding_provider == "local":
            return f"local-hash-v1-{self.embedding_dim}"
        if self.embedding_provider == "sentence-transformers":
            return self.sentence_transformer_model
        if self.embedding_provider == "openai":
            return f"openai:{self.openai_embedding_model}"
        return f"{self.embedding_provider}:unknown"

    @property
    def llm_configured(self) -> bool:
        if self.llm_provider == "demo":
            return True
        if self.llm_provider == "openai":
            return bool(self.openai_api_key or self.grok_api_key)
        if self.llm_provider == "ollama":
            return True
        return False

    @property
    def web_search_configured(self) -> bool:
        if self.web_search_provider == "none":
            return False
        return bool(self.web_search_api_key)

    @property
    def is_production(self) -> bool:
        return self.environment.strip().lower() in {"production", "prod", "staging"}

    @property
    def session_cookie_secure(self) -> bool:
        if self.cookie_secure is not None:
            return self.cookie_secure
        return self.is_production


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
