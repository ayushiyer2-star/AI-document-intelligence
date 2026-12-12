from functools import lru_cache

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

# Built-in defaults that must never reach production.
DEFAULT_SECRETS = {
    "service_api_key": "change-me-service-key",
    "secret_key": "change-me-docintel-secret",
    "minio_secret_key": "minioadmin",
}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "DocIntel"
    cors_origins: list[str] = ["http://localhost:3000", "http://localhost:8765"]  # 8765 = standalone docintel.html
    max_upload_mb: int = 100

    # Deployment profile: "development" allows the built-in dev user and default secrets; "production" refuses both.
    app_env: str = "development"

    # LLM: Claude via the Anthropic API (key stays on the server)
    anthropic_api_key: SecretStr | None = None  # ANTHROPIC_API_KEY
    claude_model: str = "claude-opus-5-5"
    claude_models_allowed: list[str] = ["claude-opus-5-5", "claude-sonnet-5-5", "claude-haiku-5-5"]
    claude_effort_chat: str = "medium"  # low | medium | high | xhigh | max
    claude_effort_analysis: str = "medium"
    claude_effort_fast: str = "low"  # query rewriting, test-set generation
    claude_max_tokens: int = 16000
    claude_chat_max_tokens: int = 32000
    claude_timeout_s: float = 300.0
    claude_max_retries: int = 3
    claude_fallbacks: bool = True  # server-side refusal fallback ("fallbacks": "default")
    ai_requests_per_minute: int = 30  # per user, for the interactive AI endpoints (cost control)
    ai_max_input_chars: int = 120_000  # per request to /api/ai/chat

    # Embeddings
    embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"

    # Data stores
    database_url: str = "postgresql+psycopg://docintel:docintel@localhost:5432/docintel"
    # Apply Alembic migrations when the API starts (backend/migrations). Docker Compose runs them once in the
    # one-shot `migrate` service instead and turns this off.
    migrate_on_startup: bool = True
    redis_url: str = "redis://localhost:6379/0"
    qdrant_url: str = "http://localhost:6333"
    qdrant_collection: str = "document_chunks"
    elasticsearch_url: str = "http://localhost:9200"
    elasticsearch_index: str = "document_chunks"

    # Object storage
    minio_endpoint: str = "localhost:9000"
    minio_access_key: str = "minioadmin"
    minio_secret_key: str = "minioadmin"
    minio_bucket: str = "documents"
    minio_quarantine_bucket: str = "quarantine"
    minio_secure: bool = False

    # Security
    auth_enabled: bool = False
    keycloak_url: str = "http://localhost:8080"  # issuer host as seen by the browser
    keycloak_internal_url: str = "http://localhost:8080"  # JWKS host as seen by the API
    keycloak_realm: str = "docintel"
    keycloak_audience: str = "docintel-api"
    service_api_key: str = "change-me-service-key"
    clamav_enabled: bool = True
    clamav_host: str = "localhost"
    clamav_port: int = 3310
    clamav_fail_closed: bool = False  # set true in production
    pii_enabled: bool = True
    spacy_model: str = "en_core_web_sm"

    # Automation & integrations
    n8n_webhook_base_url: str = "http://localhost:5678/webhook"
    public_base_url: str = "http://localhost:3000"  # links in Slack/Teams messages
    secret_key: str = "change-me-docintel-secret"  # encrypts connector & integration secrets at rest
    slack_webhook_url: str = ""  # defaults; admins can also set these in the Integrations page
    teams_webhook_url: str = ""
    slack_signing_secret: str = ""
    inbox_dir: str = "/data/inbox"  # watched-folder connectors may only read below this path
    connector_poll_seconds: int = 300

    # Live datasets (Data analysis page): links, JSON APIs and read-only SQL, fetched by this server
    # LIVE_SQL_CONNECTIONS is JSON: {"sales": "postgresql+psycopg://reader:pw@host:5432/sales"}. Use read-only logins.
    live_sql_connections: dict[str, str] = {}
    live_allow_private_urls: bool = False  # true lets links and APIs reach private/intranet addresses
    live_max_mb: int = 25
    live_max_rows: int = 100_000
    live_timeout_s: float = 60.0
    live_requests_per_minute: int = 30  # per user

    # Observability
    langfuse_enabled: bool = True
    langfuse_host: str = "http://localhost:3001"
    langfuse_public_key: str = ""
    langfuse_secret_key: str = ""

    # Processing
    ocr_lang: str = "en"
    # CPU-friendly PaddleOCR 3.x models; the server models need 10+ GB RAM per page on CPU.
    # Set both to "" to let PaddleOCR choose by ocr_lang (needed for languages PP-OCRv5 doesn't cover).
    ocr_det_model: str = "PP-OCRv5_mobile_det"
    ocr_rec_model: str = "PP-OCRv5_mobile_rec"
    ocr_max_side: int = 1600  # detection input is downscaled so its longest side is at most this
    ocr_min_text_chars: int = 40
    chunk_size: int = 1200
    chunk_overlap: int = 200
    retrieval_top_k: int = 6

    def production_problems(self) -> list[str]:
        """Settings that make a production deployment unsafe (empty list = OK)."""
        if self.app_env != "production":
            return []
        problems = [f"{name.upper()} still has its built-in default" for name, default in DEFAULT_SECRETS.items()
                    if getattr(self, name) == default]
        if not self.auth_enabled:
            problems.append("AUTH_ENABLED must be true (otherwise every request runs as the built-in admin)")
        if not self.clamav_fail_closed:
            problems.append("CLAMAV_FAIL_CLOSED must be true (files must not skip the virus scan)")
        if "docintel:docintel@" in self.database_url:
            problems.append("DATABASE_URL uses the default docintel/docintel password")
        if any(o.startswith("http://") and "localhost" not in o for o in self.cors_origins):
            problems.append("CORS_ORIGINS must use https outside localhost")
        return problems


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
