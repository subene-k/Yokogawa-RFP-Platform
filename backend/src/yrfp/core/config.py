"""Application configuration.

All settings come from environment variables prefixed ``YRFP_`` (or a local ``.env`` file in development).
Secrets are never hard-coded; production validation refuses unsafe combinations.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

Environment = Literal["dev", "test", "staging", "prod"]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="YRFP_", env_file=".env", extra="ignore")

    env: Environment = "dev"
    app_name: str = "Yokogawa AI RFP Platform"
    log_level: str = "INFO"
    log_json: bool = True

    database_url: str = "postgresql+psycopg://yrfp:change-me@localhost:5432/yrfp"
    redis_url: str = "redis://localhost:6379/0"

    # Session / cookies
    secret_key: SecretStr = SecretStr("")
    session_cookie_name: str = "yrfp_session"
    session_idle_minutes: int = 60
    session_absolute_hours: int = 12
    cookie_secure: bool = True

    # Browser origins allowed to call the API with credentials (CORS + CSRF origin check)
    allowed_origins: list[str] = Field(default_factory=lambda: ["http://localhost:5173"])
    public_base_url: str = "http://localhost:5173"
    # Phase 7 notification e-mail. Transport "smtp" (dev: Mailpit) or "mandrill" (production, D-073: Mandrill HTTP
    # API, key in the environment only). Not configured = in-app notifications only (e-mails are marked "skipped").
    mail_transport: Literal["smtp", "mandrill"] = "smtp"
    mandrill_api_key: SecretStr | None = None
    mandrill_api_url: str = "https://mandrillapp.com/api/1.0"
    mandrill_subaccount: str | None = None
    smtp_host: str | None = None
    smtp_port: int = 25
    smtp_username: str | None = None
    smtp_password: SecretStr | None = None
    smtp_starttls: bool = False
    mail_from: str = "rfp-platform@localhost"
    # Due-date reminders (D-072): a daily job e-mails assignees whose open sections are due within N days or overdue.
    due_reminder_days: int = Field(default=2, ge=0, le=14)
    due_reminder_hour_utc: int = Field(default=1, ge=0, le=23)

    # Authentication
    local_login_enabled: bool = False
    oidc_issuer: str | None = None
    oidc_client_id: str | None = None
    oidc_client_secret: SecretStr | None = None
    oidc_scopes: str = "openid email profile"
    oidc_redirect_path: str = "/api/v1/auth/oidc/callback"
    login_rate_limit_attempts: int = 10
    login_rate_limit_window_seconds: int = 900

    # Tenancy (single Yokogawa tenant per deployment)
    default_tenant_slug: str = "yokogawa"

    # AI gateway (Phase 3+). The API never holds model provider credentials.
    gateway_url: str = "http://localhost:8100"
    gateway_service_token: SecretStr | None = None

    # Celery
    celery_task_always_eager: bool = False

    # File storage and uploads
    storage_backend: Literal["local"] = "local"
    storage_dir: str = ".devdata/storage"
    max_upload_bytes: int = 200 * 1024 * 1024  # per file
    max_files_per_request: int = 50
    virus_scan: Literal["off", "clamav"] = "off"
    clamav_host: str = "clamav"
    clamav_port: int = 3310
    clamav_timeout_seconds: float = 60.0
    # A busy or restarting scanner (e.g. a signature reload) is retried before a file is marked "scan failed".
    clamav_retries: int = 2
    clamav_retry_seconds: float = 3.0

    # Document processing (Phase 3)
    ocr_enabled: bool = True  # used when the Tesseract binary is available (Docker worker image)
    tesseract_cmd: str = "tesseract"
    soffice_cmd: str = "soffice"  # LibreOffice, converts legacy .doc/.xls (Docker worker image)
    conversion_timeout_seconds: int = 180
    max_pages_per_file: int = 3000
    unpack_max_members: int = 200
    unpack_max_total_bytes: int = 1024 * 1024 * 1024
    unpack_max_ratio: int = 100
    unpack_max_depth: int = 2
    text_page_chars: int = 4000  # page size for formats without real pages (Word, text)

    # AI (all model calls go through the gateway)
    ai_enabled: bool = False
    ai_timeout_seconds: float = 900.0
    # D-095: library auto-tagging. "keyword" = deterministic vocabulary match (free, instant, for bulk loads);
    # "ai" = the auto-tag skill (light tier: local model in hybrid mode).
    library_autotag: Literal["keyword", "ai"] = "keyword"
    # Daily cap on metered AI cost per tenant (USD, UTC day); 0 = no cap. Protects against runaway bills with the
    # live provider (bulk library tagging, bulk drafting).
    ai_daily_budget_usd: float = 20.0
    # Independent AI calls of one job (file notes, bulk drafts, outline drafts) sent at the same time. 1 = one by one.
    ai_parallel_calls: int = 4
    embed_batch_size: int = 8  # passages per /v1/embed request (CPU embedder)
    # Document indexing waits out short embedder outages (model reload, container restart); queries fail fast.
    embed_retries: int = 4
    embed_retry_seconds: float = 30.0
    summary_max_chars: int = 900_000  # tender text sent for the summary (~225k tokens); above this it is flagged
    # Requirement extraction runs per chunk of the tender (AI_WORKFLOW section 4): ~25 pages / 100k characters.
    extract_chunk_chars: int = 100_000
    extract_chunk_pages: int = 25
    extract_max_chunks: int = 80  # ~2,000 pages; beyond this the extraction is flagged as incomplete

    @property
    def oidc_enabled(self) -> bool:
        return bool(self.oidc_issuer and self.oidc_client_id and self.oidc_client_secret)

    @property
    def is_production_like(self) -> bool:
        return self.env in ("staging", "prod")

    @model_validator(mode="after")
    def _validate_security(self) -> Settings:
        key = self.secret_key.get_secret_value()
        if self.is_production_like:
            problems: list[str] = []
            if len(key) < 32:
                problems.append("YRFP_SECRET_KEY must be at least 32 characters")
            if self.local_login_enabled:
                problems.append("YRFP_LOCAL_LOGIN_ENABLED must be false outside dev/test")
            if not self.oidc_enabled:
                problems.append("OIDC must be configured outside dev/test")
            if not self.cookie_secure:
                problems.append("YRFP_COOKIE_SECURE must be true outside dev/test")
            if any(o == "*" for o in self.allowed_origins):
                problems.append("Wildcard origins are not allowed")
            if self.virus_scan != "clamav":
                problems.append("YRFP_VIRUS_SCAN must be 'clamav' outside dev/test")
            if problems:
                raise ValueError("; ".join(problems))
        elif not key:
            # dev/test: still require an explicit key so sessions are not signed with an empty secret
            raise ValueError("YRFP_SECRET_KEY must be set (any random value in dev/test)")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
