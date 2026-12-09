"""Application settings loaded from environment variables."""

from functools import lru_cache
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime configuration for the PO Intelligence backend."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: Literal["development", "staging", "production"] = "development"
    log_level: str = "INFO"
    cors_origins: str = "http://localhost:3001"

    # Database
    database_url: str = Field(
        default="postgresql+psycopg://po_user:po_password_change_me@localhost:5432/po_intelligence"
    )
    postgres_host: str = "localhost"
    postgres_port: int = 5432
    postgres_user: str = "po_user"
    postgres_password: str = "po_password_change_me"
    postgres_db: str = "po_intelligence"

    # Auth stub (replace with Entra ID OIDC later)
    auth_stub_user_id: str = "stub-user-001"
    auth_stub_user_email: str = "reviewer@example.com"
    auth_stub_user_name: str = "Stub Reviewer"
    auth_stub_user_role: Literal["admin", "reviewer", "viewer"] = "admin"

    # Ollama (local/remote only — never call external AI APIs)
    ollama_base_url: str = "http://host.docker.internal:11434"
    ollama_extraction_model: str = "qwen3:14b"
    # Chat answers; defaults to extraction model when unset in older .env files
    ollama_chat_model: str = "qwen3:14b"
    ollama_vision_model: str = "qwen3-vl:8b"
    ollama_embedding_model: str = "nomic-embed-text"
    ollama_temperature: float = 0.0
    # 8k is friendlier for CPU-only hosts; raise if you have GPU headroom
    ollama_num_ctx: int = 8192
    ollama_thinking: bool = False
    ollama_timeout_seconds: int = 180
    ollama_max_retries: int = 3

    currency_conversion_note: str = (
        "Amounts are stored in the currency printed on each PO. "
        "Convert manually when comparing across currencies."
    )

    upload_dir: str = "/data/uploads"
    max_upload_mb: int = 50

    # Google Drive sync (folder link → batch PO ingest)
    # Public/"anyone with link" folders: set GOOGLE_DRIVE_API_KEY
    # Private folders: set GOOGLE_SERVICE_ACCOUNT_JSON to JSON string or file path,
    # and share the folder with that service-account email.
    google_drive_api_key: str = ""
    google_service_account_json: str = ""

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _strip_origins(cls, value: str) -> str:
        return value.strip() if isinstance(value, str) else value

    @property
    def cors_origin_list(self) -> list[str]:
        """Parse comma-separated CORS origins into a list."""
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    """Return a cached Settings instance."""
    return Settings()
